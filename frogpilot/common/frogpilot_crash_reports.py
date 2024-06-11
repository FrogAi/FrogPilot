import contextlib
import glob
import hashlib
import json
import os
import re
import requests
import sys
import threading
import time
import traceback
import uuid

from openpilot.common.basedir import BASEDIR
from openpilot.common.file_helpers import atomic_write_in_dir
from openpilot.common.params import Params
from openpilot.common.run import run_cmd_default
from openpilot.system.hardware import HARDWARE, PC
from openpilot.system.version import get_build_metadata

from openpilot.frogpilot.common import frogpilot_api, frogpilot_paths

SENTRY_HOST = "o4505034923769856.ingest.us.sentry.io"
SENTRY_KEY = "7ba43fba4cfcf1a6c0eff83d40374e43"
SENTRY_PROJECT = "4505034930651136"

FREEZE_TIMEOUT = 5  # s, as long as the manager waits for a process to end before it starts it again
SEND_INTERVAL = 60  # s

MAX_REPORTS = 20  # per build, so 250 devices can hit it in a month before Sentry's 5,000 run out

NATIVE_FRAME_PATTERN = re.compile(r"^#\d+ +(?:0x[0-9a-f]+ in )?(.+?) \((?:[\w#]+=.*)?\)(?: at (.+?):(\d+)| from (.+))?$", re.MULTILINE)
PRIVATE_PATTERN = re.compile(r"(?<=value=).*|-?\d+\.\d{3,}|(?=[a-zA-Z]*\d)[a-zA-Z\d]{8,}", re.DOTALL)


def get_native_frames(stacktrace):
  frames = []
  for function, path, lineno, library in reversed(NATIVE_FRAME_PATTERN.findall(stacktrace)):
    frames.append(make_frame(path or library or "??", function, lineno))

  return frames


def get_place(frames):
  if not frames:
    return ""

  own_frames = [frame for frame in frames if frame["in_app"]]

  frame = (own_frames or frames)[-1]

  location = frame["filename"]

  if "lineno" in frame:
    location += f":{frame['lineno']}"

  return f"{frame['function']} ({location})"


def get_python_frames(stack):
  frames = []
  for filename, lineno, function, line in stack:
    frame = make_frame(filename, function, lineno)
    frame["context_line"] = line

    frames.append(frame)

  return frames


def make_exception(error_type, value, frames):
  exception = {"type": error_type, "value": value}

  if frames:
    exception["stacktrace"] = {"frames": frames}

  return exception


def make_frame(filename, function, lineno):
  # the "openpilot" folder holds links to the folders beside it, so one file can go by two paths
  path = os.path.normpath(filename).removeprefix(f"{BASEDIR}/").removeprefix("openpilot/")

  frame = {
    "filename": path,
    "function": function,
    "in_app": path.split("/")[0] in os.listdir(BASEDIR),
  }

  if lineno:
    frame["lineno"] = int(lineno)

  return frame


@contextlib.contextmanager
def print_errors():
  try:
    yield
  except Exception:
    traceback.print_exc()


def save_exception(process):
  with print_errors():
    if not should_report():
      return

    error = traceback.TracebackException.from_exception(sys.exception(), compact=True)

    exceptions = []
    while error is not None:
      exceptions.insert(0, make_exception(error.exc_type.__name__, PRIVATE_PATTERN.sub("...", str(error)), get_python_frames(error.stack)))

      error = error.__cause__ or error.__context__

    place = get_place(exceptions[-1]["stacktrace"]["frames"])

    save_report(process, "python", place, time.time(), exceptions)


def save_freeze(pid):
  with print_errors():
    dump = run_cmd_default(["sudo", "timeout", "--signal=KILL", str(FREEZE_TIMEOUT), "gdb", "--batch", "--pid", str(pid),
                            "--ex", "thread apply all backtrace"])

    # gdb lists the main thread last
    *other_stacks, main_stack = map(get_native_frames, dump.split("\n\n"))

    place = get_place(main_stack)

    threads = [{"id": str(index), "stacktrace": {"frames": frames}} for index, frames in enumerate(other_stacks) if frames]

    save_report("ui", "native", place, time.time(), [make_exception("Frozen", place, main_stack)], threads)


def save_native_crash(crash_path, get_stacktrace, max_size):
  with print_errors():
    if not should_report():
      return

    timestamp = os.path.getmtime(crash_path)

    header = {}
    with open(crash_path) as f:
      for line in f:
        if line.startswith("CoreDump:"):
          break

        key, _, value = line.partition(": ")
        header[key] = value.strip()

    # once the file has been read, a crash of another Python process can replace it
    if os.path.getsize(crash_path) <= max_size:
      stacktrace = get_stacktrace(crash_path)
    else:
      stacktrace = ""

    process = os.path.basename(header["ExecutablePath"])

    # the manager names each Python process after its module, such as "selfdrive.controls.plannerd"
    if process.startswith("python"):
      process = header["ProcCmdline"].split()[0].split(".")[-1]

    frames = get_native_frames(stacktrace)

    place = get_place(frames)

    save_report(process, "native", place, timestamp, [make_exception(header["SignalName"], place, frames)])


def save_report(process, platform, place, timestamp, exceptions, threads=()):
  build_metadata = get_build_metadata()

  commit = build_metadata.openpilot.git_commit

  crash_hash = hashlib.sha256(f"{process} {exceptions[-1]['type']} {place}".encode()).hexdigest()
  reports_dir = frogpilot_paths.crash_reports_dir()
  report_path = os.path.join(reports_dir, f"{commit}_{crash_hash}.json")

  if os.path.exists(report_path) or len(glob.glob(f"{reports_dir}/{commit}_*")) >= MAX_REPORTS:
    return

  event_id = uuid.uuid4().hex

  event = {
    "environment": build_metadata.channel,
    "event_id": event_id,
    "exception": {"values": exceptions},
    "platform": platform,
    "release": commit,
    # without infer_ip, Sentry keeps the device's IP address and the city it's in
    "sdk": {"name": "frogpilot", "settings": {"infer_ip": "never"}, "version": "1.0"},
    "tags": {
      "agnos": HARDWARE.get_os_version(),
      "device": HARDWARE.get_device_type(),
      "process": process,
      "version": build_metadata.openpilot.version,
    },
    "threads": {"values": threads},
    "timestamp": timestamp,
    "user": {"id": Params().get("FrogPilotDongleId", encoding="utf-8")},
  }

  header = {"dsn": f"https://{SENTRY_KEY}@{SENTRY_HOST}/{SENTRY_PROJECT}", "event_id": event_id}

  os.makedirs(reports_dir, exist_ok=True)

  with atomic_write_in_dir(report_path) as f:
    f.write("\n".join(json.dumps(part) for part in (header, {"type": "event"}, event)))
    f.flush()

    # losing power could leave the report empty, which would mark it as sent
    os.fsync(f.fileno())


def send_reports():
  if should_report():
    while True:
      time.sleep(send_waiting_reports())


def send_waiting_reports():
  commit = get_build_metadata().openpilot.git_commit

  for report_path in glob.glob(f"{frogpilot_paths.crash_reports_dir()}/*.json"):
    with open(report_path, "rb") as f:
      report = f.read()

    if report:
      try:
        response = requests.post(f"https://{SENTRY_HOST}/api/{SENTRY_PROJECT}/envelope/", data=report,
                                 headers={"Content-Type": "application/x-sentry-envelope"}, timeout=frogpilot_api.REQUEST_TIMEOUT,
                                 verify=frogpilot_paths.SSL_CERTS_DIR)
      except requests.RequestException:
        continue

      if response.status_code == 429:
        return int(response.headers.get("Retry-After", SEND_INTERVAL))
      elif response.status_code >= 500:
        continue

      # an empty file keeps this build from reporting the crash again
      os.truncate(report_path, 0)

    if not os.path.basename(report_path).startswith(f"{commit}_"):
      os.remove(report_path)

  return SEND_INTERVAL


def should_report():
  openpilot = get_build_metadata().openpilot

  return not PC and not openpilot.is_dirty and openpilot.git_normalized_origin.lower().startswith("github.com/frogai/")


def start_sending():
  threading.Thread(daemon=True, target=send_reports).start()
