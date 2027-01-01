from pathlib import Path

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_settings_copy


class TestFrogPilotSettingsCopy(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.params = Params()
    self.params_copy = Params(frogpilot_paths.settings_copy_dir())

  def test_erase(self):
    copy_dir = Path(frogpilot_paths.settings_copy_dir())
    (copy_dir / ".tmp_value_later").write_text("later")  # a write that lost power
    (copy_dir / "SecOCKey").write_text("key")
    Path(self.params_copy.get_param_path("LaterKey")).write_text("later")

    self.params.put("GithubUsername", "frog", block=True)

    frogpilot_settings_copy.erase()
    frogpilot_settings_copy.update(self.params, self.params_copy)  # by something that still runs

    assert [path.name for path in copy_dir.rglob("*") if path.is_file() and path.read_text()] == ["SecOCKey"]

  def test_new_setting(self):
    self.params_copy.put("CopiedSettings", ["GithubUsername", "LaterKey"], block=True)
    self.params_copy.put("GithubUsername", "frog", block=True)
    self.params_copy.put_bool("TacoTorqueHack", True, block=True)

    for _ in range(2):
      frogpilot_settings_copy.sync(self.params)

    assert self.params.get("GithubUsername") == "frog"
    assert self.params.get("TacoTorqueHack") is None
    assert {"LaterKey", "TacoTorqueHack"}.issubset(self.params_copy.get("CopiedSettings"))

  def test_other_version(self):
    self.params.put("FrogPilotStats", {"FrogPilotDrives": 5}, block=True)
    self.params_copy.put("FrogPilotStats", {"FrogPilotDrives": 3}, block=True)
    self.params_copy.put_bool("TacoTorqueHack", True, block=True)

    frogpilot_settings_copy.sync(self.params)

    assert self.params.get("TacoTorqueHack") is True
    assert self.params_copy.get("FrogPilotStats") == {"FrogPilotDrives": 5}

  def test_sharing_refused(self):
    self.params_copy.put_bool("ShareFrogPilotData", True, block=True)
    self.params.put_bool("ShareFrogPilotData", False, block=True)

    frogpilot_settings_copy.update(self.params, self.params_copy)

    assert self.params_copy.get("ShareFrogPilotData") is None

  def test_zero(self):
    self.params_copy.put("FrogPilotStats", {"FrogPilotDrives": 3}, block=True)

    for params, key in ((self.params, "FrogPilotStats"), (self.params_copy, "SecOCKeys")):
      Path(params.get_param_path(key)).write_text("0")

    frogpilot_settings_copy.sync(self.params)

    assert self.params.get("FrogPilotStats") == {"FrogPilotDrives": 3}
    assert self.params.get("SecOCKeys") is None
