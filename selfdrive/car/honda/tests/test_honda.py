import re

from cereal import car
from opendbc.can.parser import CANParser
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.honda.carcontroller import CarController
from openpilot.selfdrive.car.honda.carstate import CarState
from openpilot.selfdrive.car.honda.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.honda.hondacan import CanBus
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR, DBC
from openpilot.selfdrive.controls.lib.events import get_display_speed
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from parameterized import parameterized

HONDA_FW_VERSION_RE = br"[A-Z0-9]{5}-[A-Z0-9]{3}(-|,)[A-Z0-9]{4}(\x00){2}$"


class TestHondaFingerprint:
  def test_fw_version_format(self):
    # Asserts all FW versions follow an expected format
    for fw_by_ecu in FW_VERSIONS.values():
      for fws in fw_by_ecu.values():
        for fw in fws:
          assert re.match(HONDA_FW_VERSION_RE, fw) is not None, fw


class TestHondaDistanceBars:
  def test_shown(self):
    CP = CarInterface.get_params(CAR.HONDA_ACCORD, gen_empty_fingerprint(), [], docs=False, experimental_long=True)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    parser = CANParser(DBC[CAR.HONDA_ACCORD]["pt"], [("ACC_HUD", 0)], CanBus(CP).pt)

    CC = car.CarControl.new_message()
    CC.hudControl.leadDistanceBars = 3
    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert parser.vl["ACC_HUD"]["HUD_DISTANCE"] == 3


class TestHondaMinEnableSpeed:
  @parameterized.expand([(CAR.HONDA_ODYSSEY, "26 mph")])
  def test_alert(self, candidate, min_enable_speed):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)

    assert get_display_speed(CP.minEnableSpeed, metric=False) == min_enable_speed
