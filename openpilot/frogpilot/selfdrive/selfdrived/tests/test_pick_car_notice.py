from opendbc.car.structs import car
from openpilot.common.hardware import HARDWARE
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD


class TestPickCarNotice(OpenpilotTestCase):
  def test_cars(self, mocker):
    for brand, device_type, notice in (("mock", "tizi", True), ("mock", "mici", False), ("honda", "tizi", False)):
      mocker.patch.object(HARDWARE, "get_device_type", return_value=device_type)

      SelfdriveD(car.CarParams.new_message(brand=brand).as_reader())

      assert (Params().get("Offroad_PickCar") is not None) == notice, (brand, device_type)
