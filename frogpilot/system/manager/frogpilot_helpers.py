import filecmp

from openpilot.common.run import run_cmd
from openpilot.system.hardware import PC

from openpilot.frogpilot.common import frogpilot_paths


def set_boot_logo(new_logo_path):
  if PC or filecmp.cmp(new_logo_path, frogpilot_paths.BOOT_LOGO_PATH, shallow=False):
    return

  mount_options = run_cmd(["findmnt", "-no", "OPTIONS", "/"])

  run_cmd(["sudo", "mount", "-o", "remount,rw", "/"])

  try:
    run_cmd(["sudo", "cp", new_logo_path, frogpilot_paths.BOOT_LOGO_PATH])
  finally:
    run_cmd(["sudo", "mount", "-o", f"remount,{mount_options}", "/"])
