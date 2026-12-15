import contextlib
import faulthandler
import fcntl
import glob
import hashlib
import json
import os
import re
import requests
import signal
import sys
import threading
import time
import traceback
import uuid

from typing import cast

from openpilot.common.basedir import BASEDIR
from openpilot.common.hardware import HARDWARE, PC
from openpilot.common.params import Params
from openpilot.common.utils import atomic_write
from openpilot.common.version import get_build_metadata

from openpilot.frogpilot.common import frogpilot_api, frogpilot_paths

SENTRY_HOST = "o4505034923769856.ingest.us.sentry.io"
SENTRY_KEY = "7ba43fba4cfcf1a6c0eff83d40374e43"
SENTRY_PROJECT = "4505034930651136"

FREEZE_TIMEOUT = 5  # s, the longest gap between frames in comma's own drives is 0.1 s
SEND_INTERVAL = 60  # s

MAX_CALLS = 10
MAX_ERRORS = 10
MAX_REPORTS = 20  # per build, so 250 devices can hit it in a month before Sentry's 5,000 run out

FREEZE_FRAME_PATTERN = re.compile(r'^  File "(.+)", line (\d+) in (.+)$', re.MULTILINE)
NATIVE_FRAME_PATTERN = re.compile(r"^#\d+ +(?:0x[0-9a-f]+ in )?(.+?) \((?:[\w#]+=.*)?\)(?: at (.+?):(\d+)| from (.+))?$", re.MULTILINE)
PRIVATE_PATTERN = re.compile(r"(?<=value=).*|-?\d+\.\d{3,}|(?=[a-zA-Z]*\d)[a-zA-Z\d]{8,}", re.DOTALL)


def end_when_frozen(screen_frames):
  if PC:
    yield from screen_frames
    return

  dump_file = sys.stderr

  with print_errors():
    save_freeze()

  with print_errors():
    os.makedirs(frogpilot_paths.crash_reports_dir(), exist_ok=True)

    # another build can be running by the time the dump is read
    dump_file = open(frogpilot_paths.freeze_dump_path(), "w")
    print(json.dumps(get_build()), file=dump_file, flush=True)

  # after the dump, the alarm goes on to what it does by default, which is ending the process
  faulthandler.register(signal.SIGALRM, chain=True, file=dump_file)

  try:
    for screen_frame in screen_frames:
      yield screen_frame

      signal.alarm(FREEZE_TIMEOUT)
  finally:
    signal.alarm(0)


def get_build():
  return {
    "description": get_build_metadata().ui_description,
    "should_report": should_report(),
  }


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


def log_error(build_description, crash_hash, process, timestamp, exception):
  message = exception["type"]

  if exception["value"]:
    message += f": {exception['value']}"

  calls = []
  if "stacktrace" in exception:
    for frame in reversed(exception["stacktrace"]["frames"][-MAX_CALLS:]):
      calls.append(get_place([frame]))

  error = {
    "build": build_description,
    "calls": calls,
    "hash": crash_hash,
    "message": message,
    "process": process,
    "timestamp": timestamp,
  }

  os.makedirs(os.path.dirname(frogpilot_paths.error_log_path()), exist_ok=True)

  with open(frogpilot_paths.error_log_lock_path(), "w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)

    other_errors = [other_error for other_error in read_error_log() if other_error["hash"] != crash_hash]

    write_file(frogpilot_paths.error_log_path(), json.dumps([error, *other_errors][:MAX_ERRORS]))


def make_exception(error_type, value, frames):
  exception = {"type": error_type, "value": value}

  if frames:
    exception["stacktrace"] = {"frames": frames}

  return exception


def make_frame(filename, function, lineno):
  path = os.path.normpath(filename).removeprefix(f"{BASEDIR}/")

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


def read_error_log():
  if not os.path.exists(frogpilot_paths.error_log_path()):
    return []

  with open(frogpilot_paths.error_log_path()) as f:
    return json.load(f)


def record_crash(build, process, platform, place, timestamp, exceptions, threads=()):
  crash_hash = hashlib.sha256(f"{process} {exceptions[-1]['type']} {place}".encode()).hexdigest()

  # a report names the build that's running
  if build["should_report"] and build == get_build():
    save_report(crash_hash, process, platform, timestamp, exceptions, threads)

  log_error(build["description"], crash_hash, process, timestamp, exceptions[-1])


def save_exception(process):
  with print_errors():
    error = traceback.TracebackException.from_exception(cast(BaseException, sys.exception()), compact=True)

    exceptions = []
    while error is not None:
      # a dict with a key for every Wi-Fi network prints the name of one it doesn't have
      if error.stack and "ssid" in str(error.stack[-1].line):
        value = "..."
      else:
        value = PRIVATE_PATTERN.sub("...", str(error))

      exceptions.insert(0, make_exception(error.exc_type.__name__, value, get_python_frames(error.stack)))

      error = error.__cause__ or error.__context__

    place = get_place(exceptions[-1]["stacktrace"]["frames"])

    record_crash(get_build(), process, "python", place, time.time(), exceptions)  # noqa: TID251


def save_freeze():
  dump_path = frogpilot_paths.freeze_dump_path()

  if not os.path.exists(dump_path):
    return

  with open(dump_path) as f:
    build, _, dump = f.read().partition("\n")

  if not dump:
    return

  stacks = []
  for thread in dump.split("\n\n"):
    stack = [traceback.FrameSummary(path, int(lineno), function) for path, lineno, function in FREEZE_FRAME_PATTERN.findall(thread)]

    stacks.append(get_python_frames(reversed(stack)))

  *other_stacks, main_stack = stacks

  place = get_place(main_stack)

  threads = [{"id": str(index), "stacktrace": {"frames": frames}} for index, frames in enumerate(other_stacks) if frames]

  record_crash(json.loads(build), "ui", "python", place, os.path.getmtime(dump_path), [make_exception("Frozen", place, main_stack)], threads)


def save_native_crash(crash_path, get_stacktrace, max_size):
  with print_errors():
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

    # the manager names each Python process after its module, such as "openpilot.selfdrive.ui.ui"
    if process.startswith("python"):
      process = header["ProcCmdline"].split()[0].split(".")[-1]

    frames = []
    for function, path, lineno, library in reversed(NATIVE_FRAME_PATTERN.findall(stacktrace)):
      frames.append(make_frame(path or library or "??", function, lineno))

    place = get_place(frames)

    record_crash(get_build(), process, "native", place, timestamp, [make_exception(header["SignalName"], place, frames)])


def save_report(crash_hash, process, platform, timestamp, exceptions, threads):
  build_metadata = get_build_metadata()

  commit = build_metadata.openpilot.git_commit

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
    "user": {"id": Params().get("FrogPilotDongleId")},
  }

  header = {"dsn": f"https://{SENTRY_KEY}@{SENTRY_HOST}/{SENTRY_PROJECT}", "event_id": event_id}

  os.makedirs(reports_dir, exist_ok=True)

  write_file(report_path, "\n".join(json.dumps(part) for part in (header, {"type": "event"}, event)))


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


def write_file(path, text):
  with atomic_write(path, overwrite=True) as f:
    f.write(text)
    f.flush()

    # losing power could leave the file empty, which would mark a report as sent and break the error log
    os.fsync(f.fileno())
