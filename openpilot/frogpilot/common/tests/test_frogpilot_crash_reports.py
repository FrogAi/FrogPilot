import os

os.environ["RAYLIB_BACKEND"] = "headless"

import ctypes
import dataclasses
import faulthandler
import json
import multiprocessing
import requests
import signal
import subprocess
import sys
import tempfile
import threading
import time

from pathlib import Path
from requests.adapters import HTTPAdapter

from openpilot.common.params import Params
from openpilot.common.test import Mocker, OpenpilotTestCase
from openpilot.common.version import BuildMetadata, OpenpilotMetadata
from openpilot.selfdrive.ui import ui
from openpilot.system import tombstoned
from openpilot.system.manager import process

from openpilot.frogpilot.common import frogpilot_api, frogpilot_crash_reports, frogpilot_paths

BUILD_METADATA = BuildMetadata(channel="FrogPilot-Testing",
                               openpilot=OpenpilotMetadata(build_style="unknown", git_commit="0123abcd", git_commit_date="date",
                                                           git_origin="https://github.com/FrogAi/Any-Name.git", is_dirty=False, release_notes="notes",
                                                           version="1.0.0"))

CRASH_FILE = """ProblemType: Crash
ExecutablePath: {executable}
ProcCmdline: {command_line}
ProcEnviron:
 TOKEN=private
Signal: 6
SignalName: SIGABRT
CoreDump: base64
 private
"""

LIBRARY_STACK = """--- stack trace ---
#0  0x00007ffff789e92c in pthread_kill () from /lib/aarch64-linux-gnu/libc.so.6
No symbol table info available.
#1  0x00007ffff784527e in raise () from /lib/aarch64-linux-gnu/libc.so.6
No symbol table info available.
"""

NATIVE_STACK = """--- stack trace ---
#0  0x00007ffff789e92c in pthread_kill () from /lib/aarch64-linux-gnu/libc.so.6
No symbol table info available.
#1  0x000055555555520c in std::function<void ()>::operator()() const (this=0x7ffff77fee70) at /usr/include/c++/13/bits/std_function.h:591
No locals.
#2  (anonymous namespace)::take (lat=33.448399999999999, name="private (x=1) at private.cc:1", q=...) at openpilot/system/loggerd/logger.cc:6
        local_secret = "private"
#3  main (c=<optimized out>, a=<optimized out>) at ./openpilot/system/loggerd/loggerd.cc:7
No locals.
"""


def find_network(ssid):
  return {}[ssid]


def find_service(name):
  return {}[name]


def freeze():
  threading.Thread(daemon=True, target=threading.Event().wait).start()

  yield False, 0., 0.

  ctypes.PyDLL(None).sleep(60)


def raise_here(error):
  raise error


def raise_there(error):
  raise error


def read_events():
  events = []
  for path in Path(frogpilot_paths.crash_reports_dir()).glob("*.json"):
    report = path.read_text()

    if report:
      events.append(json.loads(report.split("\n")[2]))

  return events


def save_crash(name="plannerd", error=ValueError, raise_error=raise_here):
  try:
    raise_error(error)
  except Exception:
    frogpilot_crash_reports.save_exception(name)


def stall():
  yield False, 0., 0.

  time.sleep(2)


def use_param():
  setting = "".join(("pri", "vate"))

  try:
    raise OSError("No answer for 1d3dc3e03047b0c7 at 33.448,-112.07404 on port 8080")
  except OSError:
    Params().put("IsMetric", setting)


class TestFrogPilotCrashReports(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.answers = []
    self.requests = []

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(frogpilot_crash_reports, "PC", False)
    mocker.patch.object(frogpilot_crash_reports.HARDWARE, "get_device_type", return_value="mici")
    mocker.patch.object(frogpilot_crash_reports.HARDWARE, "get_os_version", return_value="20.8")
    self.get_build_metadata = mocker.patch.object(frogpilot_crash_reports, "get_build_metadata", return_value=BUILD_METADATA)
    self.transport = mocker.patch.object(HTTPAdapter, "send", autospec=True, side_effect=self.answer)

  def answer(self, adapter, request, **kwargs):
    self.requests.append(request)

    status, headers = self.answers.pop(0)

    if status is None:
      raise requests.ConnectionError

    response = requests.Response()
    response.headers.update(headers)
    response.status_code = status

    return response

  def change_build(self, **changes):
    openpilot = dataclasses.replace(BUILD_METADATA.openpilot, **changes)

    self.get_build_metadata.return_value = dataclasses.replace(BUILD_METADATA, openpilot=openpilot)

  def run_screen(self, mocker, frames):
    mocker.patch.object(frogpilot_crash_reports, "FREEZE_TIMEOUT", 1)
    mocker.patch.object(ui, "MainLayout")
    mocker.patch.object(ui, "MiciMainLayout")
    mocker.patch.object(ui, "gui_app").render.return_value = frames
    mocker.patch.object(ui, "ui_state")

    def run():
      # comma's Timeout and an earlier test leave their own handlers behind in the process that runs the tests
      faulthandler.unregister(signal.SIGALRM)
      signal.signal(signal.SIGALRM, signal.SIG_DFL)

      ui.main()

      time.sleep(2)

    screen = multiprocessing.Process(target=run)
    screen.start()
    self.addCleanup(screen.kill)
    screen.join(20)

    return screen.exitcode

  def run_tombstoned(self, mocker, command_line="./loggerd private", executable="/data/openpilot/openpilot/system/loggerd/loggerd", stack=NATIVE_STACK):
    with tempfile.TemporaryDirectory() as directory:
      crash_files = [CRASH_FILE.format(command_line=command_line, executable=executable)]

      crash_path = Path(directory) / "private.crash"

      (Path(directory) / "old.crash").write_text("")

      def get_stacktrace(path):
        if stack is None:
          raise UnicodeDecodeError("utf8", b"", 0, 0, "")

        crash_path.write_text("another crash")

        return stack

      def write_crash_file(delay):
        if not crash_files:
          raise KeyboardInterrupt

        crash_path.write_text(crash_files.pop())
        crash_path.chmod(0o640)

      mocker.patch.object(tombstoned, "APPORT_DIR", f"{directory}/")
      mocker.patch.object(tombstoned, "get_apport_stacktrace", side_effect=get_stacktrace)
      mocker.patch.object(tombstoned, "run_cmd", side_effect=lambda command: subprocess.check_call(command[1:]))
      mocker.patch.object(tombstoned.os, "remove", side_effect=PermissionError)
      mocker.patch.object(tombstoned, "time").sleep.side_effect = write_crash_file
      start_sending = mocker.patch.object(frogpilot_crash_reports, "start_sending")

      with self.assertRaises(KeyboardInterrupt):
        tombstoned.main()

      assert os.listdir(directory) == []
      start_sending.assert_called_once_with()

  def test_closed_screen(self, mocker):
    assert self.run_screen(mocker, iter([(False, 0., 0.)] * 2)) == 0

  def test_crashes_at_once(self):
    start = multiprocessing.Barrier(10)

    def crash(name):
      start.wait()

      save_crash(name)

    names = {f"process{index}" for index in range(10)}

    processes = [multiprocessing.Process(target=crash, args=(name,)) for name in names]
    for crashing_process in processes:
      crashing_process.start()

    for crashing_process in processes:
      crashing_process.join()

    assert {error["process"] for error in frogpilot_crash_reports.read_error_log()} == names

  def test_error_log(self):
    save_crash(error=OSError("No answer for 1d3dc3e03047b0c7 at 33.448,-112.07404 on port 8080"))
    self.answers = [(200, {})]
    frogpilot_crash_reports.send_waiting_reports()

    error, = frogpilot_crash_reports.read_error_log()

    assert read_events() == []
    assert error["build"] == "1.0.0 / 0123ab / FrogPilot-Testing"
    assert [call.split(":")[0] for call in error["calls"]] == [
      "raise_here (openpilot/frogpilot/common/tests/test_frogpilot_crash_reports.py",
      "save_crash (openpilot/frogpilot/common/tests/test_frogpilot_crash_reports.py",
    ]
    assert error["message"] == "OSError: No answer for ... at ...,... on port 8080"
    assert error["process"] == "plannerd"

  def test_error_log_limit(self):
    names = [f"process{index}" for index in range(10)]
    for name in names:
      save_crash(name)

    self.change_build(version="1.0.1")
    save_crash(names.pop(5))

    errors = frogpilot_crash_reports.read_error_log()

    assert [error["process"] for error in errors] == ["process5", *names[::-1]]
    assert errors[0]["build"].startswith("1.0.1")

    save_crash("radard")

    assert [error["process"] for error in frogpilot_crash_reports.read_error_log()] == ["radard", "process5", *names[:0:-1]]

  def test_frozen_screen(self, mocker):
    assert self.run_screen(mocker, freeze()) == -signal.SIGALRM

    list(frogpilot_crash_reports.end_when_frozen([]))

    event, = read_events()
    exception, = event["exception"]["values"]
    thread, = event["threads"]["values"]

    frames = exception["stacktrace"]["frames"]

    assert exception["type"] == "Frozen"
    assert exception["value"].startswith("freeze (openpilot/frogpilot/common/tests/test_frogpilot_crash_reports.py:")
    assert frames[-1]["context_line"] == "ctypes.PyDLL(None).sleep(60)"
    assert ("openpilot/selfdrive/ui/ui.py", "main") in [(frame["filename"], frame["function"]) for frame in frames]
    assert thread["stacktrace"]["frames"][-1]["function"] == "wait"

  def test_frozen_screen_other_build(self, mocker):
    self.change_build(is_dirty=True)

    assert self.run_screen(mocker, freeze()) == -signal.SIGALRM

    self.change_build(version="1.0.1")
    list(frogpilot_crash_reports.end_when_frozen([]))

    error, = frogpilot_crash_reports.read_error_log()

    assert error["build"] == "1.0.0 / 0123ab / FrogPilot-Testing"
    assert error["message"] == f"Frozen: {error['calls'][0]}"
    assert error["process"] == "ui"
    assert read_events() == []

  def test_frozen_screen_pc(self, mocker):
    mocker.patch.object(frogpilot_crash_reports, "PC", True)

    assert self.run_screen(mocker, stall()) == 0

  def test_native_crash(self, mocker):
    self.run_tombstoned(mocker)

    event, = read_events()

    assert event["exception"]["values"] == [{
      "stacktrace": {
        "frames": [
          {"filename": "openpilot/system/loggerd/loggerd.cc", "function": "main", "in_app": True, "lineno": 7},
          {"filename": "openpilot/system/loggerd/logger.cc", "function": "(anonymous namespace)::take", "in_app": True, "lineno": 6},
          {"filename": "/usr/include/c++/13/bits/std_function.h", "function": "std::function<void ()>::operator()() const", "in_app": False, "lineno": 591},
          {"filename": "/lib/aarch64-linux-gnu/libc.so.6", "function": "pthread_kill", "in_app": False},
        ],
      },
      "type": "SIGABRT",
      "value": "(anonymous namespace)::take (openpilot/system/loggerd/logger.cc:6)",
    }]
    assert event["platform"] == "native"
    assert event["tags"]["process"] == "loggerd"
    assert "private" not in json.dumps(event)

  def test_native_crash_deep_in_library(self, mocker):
    self.run_tombstoned(mocker, stack=LIBRARY_STACK * 5 + NATIVE_STACK)

    error, = frogpilot_crash_reports.read_error_log()

    assert error["calls"] == ["pthread_kill (/lib/aarch64-linux-gnu/libc.so.6)", "raise (/lib/aarch64-linux-gnu/libc.so.6)"] * 5
    assert error["message"] == "SIGABRT: (anonymous namespace)::take (openpilot/system/loggerd/logger.cc:6)"

  def test_native_crash_in_library(self, mocker):
    self.run_tombstoned(mocker, command_line="openpilot.selfdrive.ui.ui", executable="/usr/local/bin/python3.12", stack=LIBRARY_STACK)

    event, = read_events()

    assert event["exception"]["values"][0]["value"] == "pthread_kill (/lib/aarch64-linux-gnu/libc.so.6)"
    assert event["tags"]["process"] == "ui"

  def test_native_crash_other_build(self, mocker):
    self.change_build(is_dirty=True)

    self.run_tombstoned(mocker)

    error, = frogpilot_crash_reports.read_error_log()

    assert error["message"] == "SIGABRT: (anonymous namespace)::take (openpilot/system/loggerd/logger.cc:6)"
    assert error["process"] == "loggerd"
    assert not os.path.exists(frogpilot_paths.crash_reports_dir())

  def test_native_crash_too_big(self, mocker):
    mocker.patch.object(tombstoned, "MAX_SIZE", 0)

    self.run_tombstoned(mocker)

    error, = frogpilot_crash_reports.read_error_log()
    event, = read_events()

    assert (error["calls"], error["message"]) == ([], "SIGABRT")
    assert event["exception"]["values"] == [{"type": "SIGABRT", "value": ""}]

  def test_native_crash_unreadable(self, mocker):
    self.run_tombstoned(mocker, stack=None)

    assert read_events() == []

  def test_network_name(self):
    for name, look_up, value in (("Home Wi-Fi", find_network, "..."), ("carState", find_service, "'carState'")):
      with self.subTest(name=name):
        save_crash(name, name, look_up)

        event, = [event for event in read_events() if event["tags"]["process"] == name]

        assert event["exception"]["values"][-1]["value"] == value

  def test_offline(self, mocker):
    finished = threading.Event()
    sleep = mocker.patch.object(frogpilot_crash_reports, "time", wraps=time).sleep

    def wait(delay):
      if sleep.call_count == 4:
        finished.set()

        sys.exit()

    sleep.side_effect = wait

    save_crash()
    self.answers = [(None, {}), (503, {}), (200, {})]

    frogpilot_crash_reports.start_sending()

    assert finished.wait(20)
    assert [call.args for call in sleep.call_args_list] == [(60,)] * 4

    bodies = {request.body for request in self.requests}

    header, item, event = (json.loads(line) for line in bodies.pop().split(b"\n"))

    assert len(self.requests) == 3
    assert not bodies
    assert header["event_id"] == event["event_id"]
    assert item == {"type": "event"}
    assert self.requests[0].headers["Content-Type"] == "application/x-sentry-envelope"
    assert self.transport.call_args.kwargs["timeout"] == frogpilot_api.REQUEST_TIMEOUT
    assert self.transport.call_args.kwargs["verify"] == frogpilot_paths.SSL_CERTS_DIR

    save_crash()

    assert read_events() == []

  def test_old_build(self):
    save_crash()
    save_crash("radard")
    self.answers = [(200, {}), (None, {})]
    frogpilot_crash_reports.send_waiting_reports()

    self.change_build(git_commit="4567cdef")
    self.answers = [(200, {})]
    frogpilot_crash_reports.send_waiting_reports()

    assert os.listdir(frogpilot_paths.crash_reports_dir()) == []

  def test_other_builds(self, mocker):
    mocker.patch.object(frogpilot_crash_reports.time, "sleep", side_effect=AssertionError)

    for case, changes in (
      ("changed", {"is_dirty": True}),
      ("fork", {"git_origin": "https://github.com/FrogAiFan/FrogPilot.git"}),
      ("PC", {}),
    ):
      with self.subTest(case=case):
        self.change_build(**changes)
        mocker.patch.object(frogpilot_crash_reports, "PC", case == "PC")

        save_crash(case)
        frogpilot_crash_reports.send_reports()

        assert frogpilot_crash_reports.read_error_log()[0]["process"] == case
        assert not os.path.exists(frogpilot_paths.crash_reports_dir())

    self.change_build()
    frogpilot_crash_reports.send_waiting_reports()

    assert self.requests == []

  def test_python_crash(self, mocker):
    Params().put("FrogPilotDongleId", "0123456789abcdef", block=True)
    mocker.patch.object(process.importlib, "import_module").return_value.main = use_param

    plannerd = multiprocessing.Process(target=process.launcher, args=("openpilot.selfdrive.controls.plannerd", "plannerd"))
    plannerd.start()
    plannerd.join()

    event, = read_events()
    cause, error = event["exception"]["values"]
    frame = error["stacktrace"]["frames"][-1]

    assert plannerd.exitcode == 1

    assert (cause["type"], cause["value"]) == ("OSError", "No answer for ... at ...,... on port 8080")
    assert cause["stacktrace"]["frames"][-1]["function"] == "use_param"
    assert error["type"] == "TypeError"
    assert error["value"].endswith("expected_type=<ParamKeyType.BOOL: 1> value=...")
    assert (frame["filename"], frame["function"], frame["in_app"]) == ("openpilot/common/params.py", "python2cpp", True)
    assert frame["context_line"].startswith("raise TypeError(")
    assert "private" not in json.dumps(event)

    assert event["environment"] == "FrogPilot-Testing"
    assert event["platform"] == "python"
    assert event["release"] == "0123abcd"
    assert event["sdk"]["settings"] == {"infer_ip": "never"}
    assert event["tags"] == {"agnos": "20.8", "device": "mici", "process": "plannerd", "version": "1.0.0"}
    assert event["user"] == {"id": "0123456789abcdef"}
    self.assertAlmostEqual(event["timestamp"], time.time(), delta=60)  # noqa: TID251

  def test_rate_limit(self, mocker):
    save_crash()
    save_crash("radard")

    for headers, delay in (({"Retry-After": "90"}, 90), ({}, 60)):
      with self.subTest(headers=headers):
        self.answers = [(429, headers)]
        sleep = mocker.patch.object(frogpilot_crash_reports, "time").sleep
        sleep.side_effect = KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
          frogpilot_crash_reports.send_reports()

        sleep.assert_called_once_with(delay)
        assert len(read_events()) == 2

  def test_refused(self):
    save_crash()
    self.answers = [(400, {})]

    frogpilot_crash_reports.send_waiting_reports()

    assert read_events() == []

  def test_repeated_crash(self):
    for index, (name, error, raise_error, saved) in enumerate((
      ("plannerd", ValueError, raise_here, 1),
      ("plannerd", ValueError, raise_here, 1),
      ("radard", ValueError, raise_here, 2),
      ("plannerd", ValueError, raise_there, 3),
      ("plannerd", KeyError, raise_here, 4),
    )):
      save_crash(name, error, raise_error)

      assert len(read_events()) == saved, index

    self.change_build(git_commit="4567cdef")
    save_crash()

    assert len(read_events()) == 5

  def test_report_limit(self):
    for index in range(21):
      save_crash(f"process{index}")

    assert len(read_events()) == 20
