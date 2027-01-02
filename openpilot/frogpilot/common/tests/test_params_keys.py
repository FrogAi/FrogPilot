import os
import subprocess

from openpilot.common.basedir import BASEDIR
from openpilot.common.params import ParamKeyFlag, Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.tools.lib.logreader import LogReader

PRIVATE_KEYS = ("AMapKey1", "FrogPilotApiToken", "FrogPilotDongleId", "FrogPilotRegistration", "MapboxPublicKey", "MapboxSecretKey", "SecOCKeys",
                "WeatherToken")


class TestParamsKeys(OpenpilotTestCase):
  def test_private_keys_not_logged(self):
    params = Params()

    for key in PRIVATE_KEYS + ("UnknownKey",):
      with open(params.get_param_path(key), "w") as f:
        f.write("secret")

    output = subprocess.check_output("./bootlog", cwd=os.path.join(BASEDIR, "openpilot/system/loggerd"), encoding="utf-8")

    log_path = next(word for word in output.split() if os.path.isfile(word))

    init_data = list(LogReader(log_path))[0].initData

    logged_params = {entry.key: entry.value for entry in init_data.params.entries}

    for key in PRIVATE_KEYS + ("UnknownKey",):
      assert logged_params[key] == b"", key

  def test_do_reboot_cleared(self):
    params = Params()
    params.put_bool("DoReboot", True, block=True)

    params.clear_all(ParamKeyFlag.CLEAR_ON_IGNITION_ON)

    assert not params.get_bool("DoReboot")

  def test_lock_doors_pending_cleared(self):
    params = Params()

    for flag in (ParamKeyFlag.CLEAR_ON_IGNITION_ON, ParamKeyFlag.CLEAR_ON_MANAGER_START):
      params.put_bool("LockDoorsPending", True, block=True)
      params.clear_all(flag)

      assert not params.get_bool("LockDoorsPending"), flag
