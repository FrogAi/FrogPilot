#!/usr/bin/env python3
import os
import shutil
import threading
from openpilot.common.hardware.hw import Paths
from openpilot.common.swaglog import cloudlog
from openpilot.system.loggerd.config import get_available_bytes, get_available_percent
from openpilot.system.loggerd.uploader import listdir_by_creation
from openpilot.system.loggerd.xattr_cache import getxattr_uncached

from openpilot.frogpilot.common import frogpilot_paths

MIN_BYTES = 5 * 1024 * 1024 * 1024
MIN_PERCENT = 10

SEGMENT, PRESERVED = object(), object()  # not strings, so no directory name can match them
# directories are deleted in this order, segments oldest first
DELETE_ORDER = (SEGMENT, 'clips', PRESERVED, 'boot', 'crash')

PRESERVE_ATTR_NAME = 'user.preserve'
PRESERVE_ATTR_VALUE = b'1'
PRESERVE_COUNT = 5

# FrogPilot variables
PRESERVE_ROUTE_ATTR_NAME = "user.preserve_route"


def list_recording_dirs(root: str, dirs_by_creation: list[str]) -> tuple[list[str], set[str]]:
  dirs, preserved, kept = [], set(), set()
  for d in dirs_by_creation:
    try:
      # loggerd sets this from its own process on userBookmark, so a cached value can be stale
      if getxattr_uncached(os.path.join(root, d), PRESERVE_ATTR_NAME) == PRESERVE_ATTR_VALUE:
        preserved.add(d)

      # FrogPilot variables
      if getxattr_uncached(os.path.join(root, d), PRESERVE_ROUTE_ATTR_NAME) == PRESERVE_ATTR_VALUE:
        kept.add(d)

      dirs.append(d)
    except FileNotFoundError:
      continue
    except OSError:  # it might be preserved, so it's left alone
      cloudlog.exception(f"issue inspecting {os.path.join(root, d)}")
  return dirs, get_preserved_segments(dirs, preserved) | kept


def get_preserved_segments(dirs_by_creation: list[str], preserved_recordings: set[str]) -> set[str]:
  # skip deleting most recent N preserved segments (and their prior segment)
  preserved = set()
  for n, d in enumerate(d for d in reversed(dirs_by_creation) if d in preserved_recordings):
    if n == PRESERVE_COUNT:
      break
    date_str, _, seg_str = d.rpartition("--")

    # ignore non-segment directories
    if not date_str:
      continue
    try:
      seg_num = int(seg_str)
    except ValueError:
      continue

    # preserve segment and two prior
    for _seg_num in range(max(0, seg_num - 2), seg_num + 1):
      preserved.add(f"{date_str}--{_seg_num}")

  return preserved


def deleter_step() -> tuple[bool, str | None]:
  out_of_bytes = get_available_bytes(default=MIN_BYTES + 1) < MIN_BYTES
  out_of_percent = get_available_percent(default=MIN_PERCENT + 1) < MIN_PERCENT
  out_of_space = out_of_percent or out_of_bytes
  if not out_of_space:
    return False, None

  dirs, preserved_dirs = list_recording_dirs(Paths.log_root(), listdir_by_creation(Paths.log_root()))

  # FrogPilot variables
  # a full path never equals "clips", "boot", or "crash", so here those go with the segments
  # a .lock here was left behind, so it doesn't keep its folder
  old_dirs = [os.path.join(root, d) for root in frogpilot_paths.old_log_roots() for d in listdir_by_creation(root)]
  old_dirs, old_preserved_dirs = list_recording_dirs("", old_dirs)
  preserved_dirs |= old_preserved_dirs

  def delete_priority(d: str) -> int:
    if d in preserved_dirs:
      return DELETE_ORDER.index(PRESERVED)
    return DELETE_ORDER.index(d if d in DELETE_ORDER else SEGMENT)

  # remove the earliest directory we can
  for delete_dir in sorted(old_dirs + dirs, key=delete_priority):
    delete_path = os.path.join(Paths.log_root(), delete_dir)

    try:
      if delete_dir not in old_dirs and any(name.endswith(".lock") for name in os.listdir(delete_path)):
        continue
      cloudlog.info(f"deleting {delete_path}")
      shutil.rmtree(delete_path)
      return True, delete_path
    except FileNotFoundError:
      continue
    except OSError:
      cloudlog.exception(f"issue deleting {delete_path}")
  return True, None


def deleter_thread(exit_event: threading.Event):
  while not exit_event.is_set():
    out_of_space, _ = deleter_step()
    exit_event.wait(.1 if out_of_space else 30)


def main():
  deleter_thread(threading.Event())


if __name__ == "__main__":
  main()
