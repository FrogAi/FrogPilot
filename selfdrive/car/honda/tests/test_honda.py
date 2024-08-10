import re

from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.honda.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR
from openpilot.selfdrive.controls.lib.events import get_display_speed
from parameterized import parameterized

HONDA_FW_VERSION_RE = br"[A-Z0-9]{5}-[A-Z0-9]{3}(-|,)[A-Z0-9]{4}(\x00){2}$"


class TestHondaFingerprint:
  def test_fw_version_format(self):
    # Asserts all FW versions follow an expected format
    for fw_by_ecu in FW_VERSIONS.values():
      for fws in fw_by_ecu.values():
        for fw in fws:
          assert re.match(HONDA_FW_VERSION_RE, fw) is not None, fw


class TestHondaMinEnableSpeed:
  @parameterized.expand([(CAR.HONDA_ODYSSEY, "26 mph")])
  def test_alert(self, candidate, min_enable_speed):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)

    assert get_display_speed(CP.minEnableSpeed, metric=False) == min_enable_speed
