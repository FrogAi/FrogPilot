from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.toyota.carcontroller import CarController
from openpilot.selfdrive.car.toyota.carstate import CarState
from openpilot.selfdrive.car.toyota.interface import CarInterface
from openpilot.selfdrive.car.toyota.values import CAR

SECOC_KEY = bytes(range(16))  # made up


class TestSecOCKey:
  def start_card(self):
    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_PRIME)

    Params().put_bool("OpenpilotEnabledToggle", True)
    card = Car(CI=CarInterface(CP, CarController, CarState))

    # controlsd reads this copy
    with car.CarParams.from_bytes(Params().get("CarParams")) as saved_CP:
      assert saved_CP.secOcKeyAvailable == card.CP.secOcKeyAvailable

    return card

  def test_key_file(self, mocker):
    mocker.patch("openpilot.selfdrive.car.card.open", mocker.mock_open(read_data=SECOC_KEY.hex() + "\n"), create=True)

    assert self.start_card().CI.CC.secoc_key == SECOC_KEY

  def test_no_key(self):
    assert not self.start_card().CP.secOcKeyAvailable

  def test_saved_key(self):
    Params().put("SecOCKey", SECOC_KEY.hex())
    card = self.start_card()

    assert card.CP.secOcKeyAvailable
    assert card.CI.CC.secoc_key == SECOC_KEY
