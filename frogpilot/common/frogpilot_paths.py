import os

from pathlib import Path

from openpilot.system.hardware import PC
from openpilot.system.hardware.hw import Paths

SSL_CERTS_DIR = "/etc/ssl/certs"


def api_lock_path():
  if PC:
    return os.path.join(Paths.comma_home(), "frogpilot_api.lock")
  else:
    return "/tmp/frogpilot_api.lock"


def private_key_path():
  return Path(Paths.persist_root(), "comma/id_rsa")
