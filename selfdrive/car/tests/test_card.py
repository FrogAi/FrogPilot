from parameterized import parameterized

from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.toyota.carcontroller import CarController
from openpilot.selfdrive.car.toyota.carstate import CarState
from openpilot.selfdrive.car.toyota.interface import CarInterface
from openpilot.selfdrive.car.toyota.values import CAR


class TestCard:
  @parameterized.expand([
    (None, True),
    ("0123456789abcdef0123456789abcdef", False),
  ])
  def test_dashcam_without_secoc_key(self, key, dashcam):
    params = Params()
    params.put_bool("OpenpilotEnabledToggle", True)
    if key is not None:
      params.put("SecOCKey", key)

    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_PRIME)
    Car(CI=CarInterface(CP, CarController, CarState))

    with car.CarParams.from_bytes(params.get("CarParams")) as CP:
      assert CP.passive == dashcam
      assert (CP.safetyConfigs[0].safetyModel == "noOutput") == dashcam

  def test_secoc_key_not_hex(self):
    Params().put("SecOCKey", "0123456789abcdef0123456789abcdeg")

    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_PRIME)
    card = Car(CI=CarInterface(CP, CarController, CarState))
    assert not card.CP.secOcKeyAvailable
