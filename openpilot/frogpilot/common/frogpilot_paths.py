import os

from openpilot.common.hardware import PC
from openpilot.common.hardware.hw import Paths

SSL_CERTS_DIR = "/etc/ssl/certs"


def api_lock_path():
  if PC:
    return os.path.join(Paths.comma_home(), "frogpilot_api.lock")
  else:
    return "/tmp/frogpilot_api.lock"
