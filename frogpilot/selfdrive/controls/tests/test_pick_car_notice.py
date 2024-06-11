from openpilot.common.params import Params
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.car.mock.values import CAR as MOCK
from openpilot.selfdrive.controls.controlsd import Controls


class TestPickCarNotice:
  def test_cars(self):
    params = Params()

    for platform, notice in ((MOCK.MOCK, True), (HONDA.HONDA_CIVIC, False)):
      params.put("CarParams", interfaces[platform][0].get_non_essential_params(platform).to_bytes())

      Controls()

      assert (params.get("Offroad_PickCar") is not None) == notice, platform
