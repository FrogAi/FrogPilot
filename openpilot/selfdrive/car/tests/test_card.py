from opendbc.car.car_helpers import interfaces
from opendbc.car.structs import car
from opendbc.car.toyota.values import CAR
from openpilot.common.parameterized import parameterized
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car


class TestCard(OpenpilotTestCase):
  @parameterized.expand([
    (None, True),
    ("0123456789abcdef0123456789abcdef", False),
  ])
  def test_dashcam_without_secoc_key(self, key, dashcam):
    params = Params()
    params.put_bool("OpenpilotEnabledToggle", True, block=True)
    if key is not None:
      params.put("SecOCKey", key, block=True)

    CarInterface = interfaces[CAR.TOYOTA_RAV4_PRIME]
    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_PRIME)
    Car(CI=CarInterface(CP), RI=CarInterface.RadarInterface(CP))

    with car.CarParams.from_bytes(params.get("CarParams")) as CP:
      assert CP.passive == dashcam
      assert (CP.safetyConfigs[0].safetyModel == "noOutput") == dashcam

  def test_secoc_key_not_hex(self):
    Params().put("SecOCKey", "0123456789abcdef0123456789abcdeg", block=True)

    CarInterface = interfaces[CAR.TOYOTA_RAV4_PRIME]
    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_PRIME)
    card = Car(CI=CarInterface(CP), RI=CarInterface.RadarInterface(CP))
    assert not card.CP.secOcKeyAvailable
