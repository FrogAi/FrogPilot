import os

from openpilot.common.basedir import BASEDIR
from openpilot.common.hardware import PC
from openpilot.common.hardware.hw import Paths

BOOT_LOGO_PATH = "/usr/comma/bg.png"
BORDERS_PATH = os.path.join(BASEDIR, "openpilot/frogpilot/system/assets/borders.json")
CITIES_PATH = os.path.join(BASEDIR, "openpilot/frogpilot/system/assets/cities.json")  # changed from GeoNames (https://www.geonames.org), CC BY 4.0
FROGPILOT_BOOT_LOGO_PATH = os.path.join(BASEDIR, "openpilot/frogpilot/selfdrive/assets/images/bg.png")
FROGPILOT_DIR = os.path.join(BASEDIR, "openpilot/frogpilot")
FROGPILOT_ICONS_DIR = os.path.join(BASEDIR, "openpilot/frogpilot/selfdrive/assets/icons")
OLD_OPENPILOT_DIR = "/data/safe_staging/old_openpilot"
OLD_SETTINGS_DIR = "/data/safe_staging/old_settings"
SSL_CERTS_DIR = "/etc/ssl/certs"
STOCK_BOOT_LOGO_PATH = os.path.join(BASEDIR, "openpilot/frogpilot/selfdrive/assets/images/stock_bg.png")
THEME_DIR = os.path.join(BASEDIR, "openpilot/frogpilot/selfdrive/assets/themes/frog")
UPDATES_PAUSED_PATH = "/cache/on_backup"


def api_lock_path():
  if PC:
    return os.path.join(Paths.comma_home(), "frogpilot_api.lock")
  else:
    return "/tmp/frogpilot_api.lock"


def crash_reports_dir():
  if PC:
    return os.path.join(Paths.comma_home(), "crash_reports")
  else:
    return "/data/frogpilot/crash_reports"


def error_log_lock_path():
  return f"{error_log_path()}.lock"


def error_log_path():
  if PC:
    return os.path.join(Paths.comma_home(), "error_log.json")
  else:
    return "/data/frogpilot/error_log.json"


def freeze_dump_path():
  return os.path.join(crash_reports_dir(), "freeze.txt")


def old_log_roots():
  log_root = Paths.log_root().rstrip("/")

  return [f"{log_root}_HD", f"{log_root}_konik"]


def settings_copy_dir():
  if PC:
    return os.path.join(Paths.comma_home(), "cache/params")
  else:
    return "/cache/params" + os.environ.get("OPENPILOT_PREFIX", "")
