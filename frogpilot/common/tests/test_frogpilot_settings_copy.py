import json
import pytest

from pathlib import Path

from openpilot.common.params import Params

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_settings_copy


class TestFrogPilotSettingsCopy:
  @pytest.fixture(autouse=True)
  def setup(self):
    self.params = Params()
    self.params_copy = Params(frogpilot_paths.settings_copy_dir())

  def test_erase(self):
    copy_dir = Path(frogpilot_paths.settings_copy_dir())
    (copy_dir / ".tmp_value_later").write_text("later")  # a write that lost power
    (copy_dir / "SecOCKey").write_text("key")
    Path(self.params_copy.get_param_path("LaterKey")).write_text("later")

    frogpilot_settings_copy.erase()

    assert [path.name for path in copy_dir.rglob("*") if path.is_file() and path.read_text()] == ["SecOCKey"]

  def test_new_setting(self):
    self.params_copy.put("CopiedSettings", '["GithubUsername", "LaterKey"]')
    self.params_copy.put("GithubUsername", "frog")
    self.params_copy.put_bool("TacoTorqueHack", True)

    for _ in range(2):
      frogpilot_settings_copy.sync(self.params)

    assert self.params.get("GithubUsername") == b"frog"
    assert self.params.get("TacoTorqueHack") is None
    assert {"LaterKey", "TacoTorqueHack"}.issubset(json.loads(self.params_copy.get("CopiedSettings")))

  def test_other_version(self):
    self.params.put("FrogPilotStats", '{"FrogPilotDrives": 5}')
    self.params_copy.put("FrogPilotStats", '{"FrogPilotDrives": 3}')
    self.params_copy.put_bool("TacoTorqueHack", True)

    frogpilot_settings_copy.sync(self.params)

    assert self.params.get_bool("TacoTorqueHack")
    assert self.params_copy.get("FrogPilotStats") == b'{"FrogPilotDrives": 5}'

  def test_sharing_refused(self):
    self.params_copy.put_bool("ShareFrogPilotData", True)
    self.params.put_bool("ShareFrogPilotData", False)

    frogpilot_settings_copy.update(self.params, self.params_copy)

    assert self.params_copy.get("ShareFrogPilotData") is None

  def test_zero(self):
    self.params_copy.put("FrogPilotStats", '{"FrogPilotDrives": 3}')

    for params, key in ((self.params, "FrogPilotStats"), (self.params_copy, "SecOCKeys")):
      Path(params.get_param_path(key)).write_text("0")

    frogpilot_settings_copy.sync(self.params)

    assert self.params.get("FrogPilotStats") == b'{"FrogPilotDrives": 3}'
    assert self.params.get("SecOCKeys") is None
