import dataclasses
import gc
import json
import multiprocessing
import os
import pytest
import requests
import runpy
import signal
import struct
import subprocess
import sys
import threading
import time

from pathlib import Path
from requests.adapters import HTTPAdapter

from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.system import tombstoned
from openpilot.system.manager import process
from openpilot.system.version import BuildMetadata, OpenpilotMetadata

from openpilot.frogpilot.common import frogpilot_api, frogpilot_crash_reports, frogpilot_paths

BUILD_METADATA = BuildMetadata(channel="FrogPilot-Staging",
                               openpilot=OpenpilotMetadata(build_style="unknown", git_commit="0123abcd", git_commit_date="date",
                                                           git_origin="https://github.com/FrogAi/Any-Name.git", is_dirty=False, release_notes="notes",
                                                           version="0.9.7"))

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

FROZEN_STACKS = """[New LWP 1201]

Thread 2 (Thread 0x7bbf357fa6c0 (LWP 1201) "QDBusConnection"):
#0  0x00007bbf6471b3dd in poll () from /lib/aarch64-linux-gnu/libc.so.6

Thread 1 (Thread 0x7bbf6401cfc0 (LWP 1200) "ui"):
#0  0x00007bbf646fa1d6 in pause () from /lib/aarch64-linux-gnu/libc.so.6
#1  0x000059761133fdfb in UIState::update (this=0x597611512ff8 <private>) at selfdrive/ui/ui.cc:308
#2  0x0000597611317fe3 in main (argc=1, argv=0x7ffc8330b138) at selfdrive/ui/main.cc:29
[Inferior 1 (process 1200) detached]"""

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
#2  (anonymous namespace)::take (lat=33.448399999999999, name="private (x=1) at private.cc:1", q=...) at system/loggerd/logger.cc:6
        local_secret = "private"
#3  main (c=<optimized out>, a=<optimized out>) at ./system/loggerd/loggerd.cc:7
No locals.
"""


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


def save_setting(value):
  raise TypeError(f"Can't save value={value}")


def use_param():
  setting = "".join(("pri", "vate"))

  try:
    raise OSError("No answer for 1d3dc3e03047b0c7 at 33.448,-112.07404 on port 8080")
  except OSError:
    save_setting(setting)


class TestFrogPilotCrashReports:
  @pytest.fixture(autouse=True)
  def setup(self, mocker):
    self.answers = []
    self.requests = []

    mocker.patch.object(frogpilot_crash_reports, "PC", False)
    mocker.patch.object(frogpilot_crash_reports.HARDWARE, "get_device_type", return_value="tici")
    mocker.patch.object(frogpilot_crash_reports.HARDWARE, "get_os_version", return_value="20.8")
    mocker.patch.object(process, "PC", False)
    self.get_build_metadata = mocker.patch.object(frogpilot_crash_reports, "get_build_metadata", return_value=BUILD_METADATA)
    self.transport = mocker.patch.object(HTTPAdapter, "send", autospec=True, side_effect=self.answer)

  @pytest.fixture
  def screen(self):
    screen = process.NativeProcess("ui", "", ["sleep", "60"], None, watchdog_max_dt=5)
    screen.start()
    screen.watchdog_seen = True

    watchdog_path = self.kick_watchdog(screen, 1)

    yield screen

    screen.stop(sig=signal.SIGKILL)
    watchdog_path.unlink()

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

  def kick_watchdog(self, screen, timestamp):
    watchdog_path = Path(f"{process.WATCHDOG_FN}{screen.proc.pid}")
    watchdog_path.write_bytes(struct.pack("Q", timestamp))

    return watchdog_path

  def run_tombstoned(self, mocker, tmp_path, command_line="./loggerd private", executable="/data/openpilot/system/loggerd/loggerd", stack=NATIVE_STACK):
    crash_files = [CRASH_FILE.format(command_line=command_line, executable=executable)]

    crash_path = tmp_path / "private.crash"

    (tmp_path / "old.crash").write_text("")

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

    mocker.patch.object(tombstoned, "APPORT_DIR", f"{tmp_path}/")
    mocker.patch.object(tombstoned, "get_apport_stacktrace", side_effect=get_stacktrace)
    mocker.patch.object(tombstoned, "run_cmd", side_effect=lambda command: subprocess.check_call(command[1:]))
    mocker.patch.object(tombstoned.os, "remove", side_effect=PermissionError)
    mocker.patch.object(tombstoned, "time").sleep.side_effect = write_crash_file
    start_sending = mocker.patch.object(frogpilot_crash_reports, "start_sending")

    with pytest.raises(KeyboardInterrupt):
      tombstoned.main()

    assert os.listdir(tmp_path) == []
    start_sending.assert_called_once_with()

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
    assert error["build"] == "0.9.7 / 0123ab / FrogPilot-Staging"
    assert [call.split(":")[0] for call in error["calls"]] == [
      "raise_here (frogpilot/common/tests/test_frogpilot_crash_reports.py",
      "save_crash (frogpilot/common/tests/test_frogpilot_crash_reports.py",
    ]
    assert error["message"] == "OSError: No answer for ... at ...,... on port 8080"
    assert error["process"] == "plannerd"

  def test_error_log_limit(self):
    names = [f"process{index}" for index in range(10)]
    for name in names:
      save_crash(name)

    self.change_build(version="0.9.8")
    save_crash(names.pop(5))

    errors = frogpilot_crash_reports.read_error_log()

    assert [error["process"] for error in errors] == ["process5", *names[::-1]]
    assert errors[0]["build"].startswith("0.9.8")

    save_crash("radard")

    assert [error["process"] for error in frogpilot_crash_reports.read_error_log()] == ["radard", "process5", *names[:0:-1]]

  def test_frozen_screen(self, mocker, screen):
    frozen_screen = screen.proc
    stacks_read = multiprocessing.Event()

    def read_stacks(command):
      assert command[command.index("--pid") + 1] == str(frozen_screen.pid)

      stacks_read.wait(20)

      return FROZEN_STACKS

    mocker.patch.object(frogpilot_crash_reports, "run_cmd_default", side_effect=read_stacks)

    screen.check_watchdog(True)

    assert screen.proc == frozen_screen

    stacks_read.set()
    screen.freeze_saver.join()
    screen.check_watchdog(True)

    event, = read_events()
    thread, = event["threads"]["values"]

    assert screen.proc != frozen_screen
    assert event["exception"]["values"] == [{
      "stacktrace": {
        "frames": [
          {"filename": "selfdrive/ui/main.cc", "function": "main", "in_app": True, "lineno": 29},
          {"filename": "selfdrive/ui/ui.cc", "function": "UIState::update", "in_app": True, "lineno": 308},
          {"filename": "/lib/aarch64-linux-gnu/libc.so.6", "function": "pause", "in_app": False},
        ],
      },
      "type": "Frozen",
      "value": "UIState::update (selfdrive/ui/ui.cc:308)",
    }]
    assert event["platform"] == "native"
    assert event["tags"]["process"] == "ui"
    assert [frame["function"] for frame in thread["stacktrace"]["frames"]] == ["poll"]
    assert "private" not in json.dumps(event)

  def test_frozen_screen_again(self, mocker, screen):
    run_cmd_default = mocker.patch.object(frogpilot_crash_reports, "run_cmd_default", return_value=FROZEN_STACKS)

    screen.check_watchdog(True)
    screen.freeze_saver.join()

    self.kick_watchdog(screen, time.monotonic_ns())
    screen.check_watchdog(True)

    self.kick_watchdog(screen, 2)
    run_cmd_default.return_value = FROZEN_STACKS.replace("UIState::update", "MapWindow::paintGL")

    screen.check_watchdog(True)
    screen.freeze_saver.join()

    assert len(read_events()) == 2

  def test_frozen_screen_other_build(self, mocker, screen):
    mocker.patch.object(frogpilot_crash_reports, "run_cmd_default", return_value=FROZEN_STACKS)
    self.change_build(is_dirty=True)

    screen.check_watchdog(True)
    screen.freeze_saver.join()

    error, = frogpilot_crash_reports.read_error_log()

    assert error["message"] == "Frozen: UIState::update (selfdrive/ui/ui.cc:308)"
    assert error["process"] == "ui"
    assert read_events() == []

  def test_frozen_screen_unreadable(self, mocker, screen, tmp_path):
    frozen_screen = screen.proc

    for name, command in (("gdb", "sleep 60"), ("sudo", '"$@"')):
      program_path = tmp_path / name
      program_path.write_text(f"#!/bin/sh\nexec {command}\n")
      program_path.chmod(0o755)

    mocker.patch.dict(os.environ, {"PATH": f"{tmp_path}:{os.environ['PATH']}"})
    mocker.patch.object(frogpilot_crash_reports, "FREEZE_TIMEOUT", 0.1)

    screen.check_watchdog(True)
    screen.freeze_saver.join(20)
    screen.check_watchdog(True)

    event, = read_events()

    assert screen.proc != frozen_screen
    assert event["exception"]["values"] == [{"type": "Frozen", "value": ""}]

  def test_modeld_crash(self, mocker):
    mocker.patch.object(gc, "disable", side_effect=RuntimeError)
    mocker.patch.object(sys, "argv", ["modeld.py"])

    modeld = multiprocessing.Process(target=runpy.run_path, args=(os.path.join(BASEDIR, "selfdrive/modeld/modeld.py"),), kwargs={"run_name": "__main__"})
    modeld.start()
    modeld.join()

    event, = read_events()

    assert modeld.exitcode == 1
    assert event["tags"]["process"] == "modeld"

  def test_native_crash(self, mocker, tmp_path):
    self.run_tombstoned(mocker, tmp_path)

    event, = read_events()

    assert event["exception"]["values"] == [{
      "stacktrace": {
        "frames": [
          {"filename": "system/loggerd/loggerd.cc", "function": "main", "in_app": True, "lineno": 7},
          {"filename": "system/loggerd/logger.cc", "function": "(anonymous namespace)::take", "in_app": True, "lineno": 6},
          {"filename": "/usr/include/c++/13/bits/std_function.h", "function": "std::function<void ()>::operator()() const", "in_app": False, "lineno": 591},
          {"filename": "/lib/aarch64-linux-gnu/libc.so.6", "function": "pthread_kill", "in_app": False},
        ],
      },
      "type": "SIGABRT",
      "value": "(anonymous namespace)::take (system/loggerd/logger.cc:6)",
    }]
    assert event["platform"] == "native"
    assert event["tags"]["process"] == "loggerd"
    assert "private" not in json.dumps(event)

  def test_native_crash_deep_in_library(self, mocker, tmp_path):
    self.run_tombstoned(mocker, tmp_path, stack=LIBRARY_STACK * 5 + NATIVE_STACK)

    error, = frogpilot_crash_reports.read_error_log()

    assert error["calls"] == ["pthread_kill (/lib/aarch64-linux-gnu/libc.so.6)", "raise (/lib/aarch64-linux-gnu/libc.so.6)"] * 5
    assert error["message"] == "SIGABRT: (anonymous namespace)::take (system/loggerd/logger.cc:6)"

  def test_native_crash_in_library(self, mocker, tmp_path):
    self.run_tombstoned(mocker, tmp_path, command_line="selfdrive.controls.plannerd", executable="/usr/local/venv/bin/python3.11", stack=LIBRARY_STACK)

    event, = read_events()

    assert event["exception"]["values"][0]["value"] == "pthread_kill (/lib/aarch64-linux-gnu/libc.so.6)"
    assert event["tags"]["process"] == "plannerd"

  def test_native_crash_other_build(self, mocker, tmp_path):
    self.change_build(is_dirty=True)

    self.run_tombstoned(mocker, tmp_path)

    error, = frogpilot_crash_reports.read_error_log()

    assert error["message"] == "SIGABRT: (anonymous namespace)::take (system/loggerd/logger.cc:6)"
    assert error["process"] == "loggerd"
    assert not os.path.exists(frogpilot_paths.crash_reports_dir())

  def test_native_crash_too_big(self, mocker, tmp_path):
    mocker.patch.object(tombstoned, "MAX_SIZE", 0)

    self.run_tombstoned(mocker, tmp_path)

    error, = frogpilot_crash_reports.read_error_log()
    event, = read_events()

    assert (error["calls"], error["message"]) == ([], "SIGABRT")
    assert event["exception"]["values"] == [{"type": "SIGABRT", "value": ""}]

  def test_native_crash_unreadable(self, mocker, tmp_path):
    self.run_tombstoned(mocker, tmp_path, stack=None)

    assert read_events() == []

  @pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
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

  @pytest.mark.parametrize("case,changes", [("changed", {"is_dirty": True}), ("fork", {"git_origin": "https://github.com/FrogAiFan/FrogPilot.git"}),
                                            ("PC", {})])
  def test_other_builds(self, mocker, case, changes):
    self.change_build(**changes)
    mocker.patch.object(frogpilot_crash_reports, "PC", case == "PC")
    mocker.patch.object(frogpilot_crash_reports, "time", wraps=time).sleep.side_effect = AssertionError

    save_crash(case)
    frogpilot_crash_reports.send_reports()

    assert frogpilot_crash_reports.read_error_log()[0]["process"] == case
    assert not os.path.exists(frogpilot_paths.crash_reports_dir())

  def test_python_crash(self, mocker):
    Params().put("FrogPilotDongleId", "0123456789abcdef")
    mocker.patch.object(process.importlib, "import_module").return_value.main = use_param

    plannerd = multiprocessing.Process(target=process.launcher, args=("selfdrive.controls.plannerd", "plannerd"))
    plannerd.start()
    plannerd.join()

    event, = read_events()
    cause, error = event["exception"]["values"]
    first_frame, *_, last_frame = error["stacktrace"]["frames"]

    assert plannerd.exitcode == 1

    assert (cause["type"], cause["value"]) == ("OSError", "No answer for ... at ...,... on port 8080")
    assert cause["stacktrace"]["frames"][-1]["function"] == "use_param"
    assert (error["type"], error["value"]) == ("TypeError", "Can't save value=...")
    assert (first_frame["filename"], first_frame["function"], first_frame["in_app"]) == ("system/manager/process.py", "launcher", True)
    assert (last_frame["function"], last_frame["context_line"]) == ("save_setting", 'raise TypeError(f"Can\'t save value={value}")')
    assert "private" not in json.dumps(event)

    assert event["environment"] == "FrogPilot-Staging"
    assert event["platform"] == "python"
    assert event["release"] == "0123abcd"
    assert event["sdk"]["settings"] == {"infer_ip": "never"}
    assert event["tags"] == {"agnos": "20.8", "device": "tici", "process": "plannerd", "version": "0.9.7"}
    assert event["timestamp"] == pytest.approx(time.time(), abs=60)
    assert event["user"] == {"id": "0123456789abcdef"}

  @pytest.mark.parametrize("headers,delay", [({"Retry-After": "90"}, 90), ({}, 60)])
  def test_rate_limit(self, mocker, headers, delay):
    save_crash()
    save_crash("radard")
    self.answers = [(429, headers)]
    sleep = mocker.patch.object(frogpilot_crash_reports, "time").sleep
    sleep.side_effect = KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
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

  @pytest.mark.parametrize("case", ["crash", "language", "PC", "sensord"])
  def test_restart(self, mocker, screen, case):
    stopped_screen = screen.proc

    if case == "crash":
      stopped_screen.kill()
      stopped_screen.join()
    elif case == "language":
      self.kick_watchdog(screen, 0)
    elif case == "PC":
      mocker.patch.object(process, "PC", True)
    else:
      screen.name = case

    screen.check_watchdog(True)

    assert screen.proc != stopped_screen
