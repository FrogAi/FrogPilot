import os

from openpilot.common.basedir import BASEDIR
from openpilot.common.hardware import PC
from openpilot.common.hardware.hw import Paths

BOOT_LOGO_PATH = "/usr/comma/bg.png"
FROGPILOT_BOOT_LOGO_PATH = os.path.join(BASEDIR, "openpilot/frogpilot/selfdrive/assets/images/bg.png")
SSL_CERTS_DIR = "/etc/ssl/certs"
STOCK_BOOT_LOGO_PATH = os.path.join(BASEDIR, "openpilot/frogpilot/selfdrive/assets/images/stock_bg.png")


def api_lock_path():
  if PC:
    return os.path.join(Paths.comma_home(), "frogpilot_api.lock")
  else:
    return "/tmp/frogpilot_api.lock"
