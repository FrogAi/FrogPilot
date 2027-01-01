import ctypes
import os
import shutil
import subprocess

from pathlib import Path

from openpilot.common.basedir import BASEDIR
from openpilot.common.git import get_commit
from openpilot.common.hardware import HARDWARE
from openpilot.common.hardware.comma.agnos import get_partition_path, get_target_slot_number

from openpilot.frogpilot.common import frogpilot_paths

AT_FDCWD = -100  # linux/fcntl.h
RENAME_EXCHANGE = 2  # linux/fs.h


def get_old_agnos_version():
  return subprocess.check_output(["bash", "-c", "unset AGNOS_VERSION && source launch_env.sh && echo -n $AGNOS_VERSION"],
                                 cwd=frogpilot_paths.OLD_OPENPILOT_DIR, encoding="utf8")


def is_available():
  if not os.path.isdir(frogpilot_paths.OLD_OPENPILOT_DIR):
    return False

  old_agnos_version = get_old_agnos_version()
  if old_agnos_version == HARDWARE.get_os_version():
    return True

  other_system = get_partition_path(get_target_slot_number(), {"name": "system"})

  return subprocess.check_output(["debugfs", "-R", "cat /VERSION", other_system], encoding="utf8").strip() == old_agnos_version


def restore():
  # A version that couldn't be built never changed the settings, so they have no copy
  if os.path.isdir(frogpilot_paths.OLD_SETTINGS_DIR):
    # Not at the top, since the error window also opens when Params couldn't be built
    from openpilot.common.params import Params

    settings_dir = Params().get_param_path()

    # The old ones first, since losing power in between would start the new version with none
    shutil.copytree(frogpilot_paths.OLD_SETTINGS_DIR, settings_dir, dirs_exist_ok=True)

    for key in set(os.listdir(settings_dir)).difference(os.listdir(frogpilot_paths.OLD_SETTINGS_DIR)):
      os.remove(os.path.join(settings_dir, key))

  Path(frogpilot_paths.UPDATES_PAUSED_PATH).write_text(get_commit(frogpilot_paths.OLD_OPENPILOT_DIR))

  if get_old_agnos_version() != HARDWARE.get_os_version():
    set_active = ["abctl", "--set_active", str(get_target_slot_number())]

    # It exits with 0 when it fails too, and a switch that only half took leaves a device that can't start
    while True:
      output = subprocess.check_output(set_active, encoding="utf8", stderr=subprocess.STDOUT)
      if "No such file or directory" not in output and "lun as boot lun" in output:
        break

  os.sync()

  # In one step, since losing power between two would leave no version to start
  libc = ctypes.CDLL(None, use_errno=True)
  if libc.renameat2(AT_FDCWD, BASEDIR.encode(), AT_FDCWD, frogpilot_paths.OLD_OPENPILOT_DIR.encode(), RENAME_EXCHANGE) != 0:
    raise OSError(ctypes.get_errno(), "The versions couldn't trade places")

  os.sync()


def save_settings(params):
  if os.path.isdir(frogpilot_paths.OLD_OPENPILOT_DIR) and not os.path.isdir(frogpilot_paths.OLD_SETTINGS_DIR):
    unfinished_dir = f"{frogpilot_paths.OLD_SETTINGS_DIR}.tmp"

    shutil.copytree(params.get_param_path(), unfinished_dir, dirs_exist_ok=True)

    # On disk before it gets its name, so losing power can't leave half a copy that counts
    os.sync()
    os.rename(unfinished_dir, frogpilot_paths.OLD_SETTINGS_DIR)
