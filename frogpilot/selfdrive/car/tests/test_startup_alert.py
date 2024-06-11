import dataclasses

from cereal import car
from openpilot.selfdrive.car import car_helpers
from openpilot.system.version import get_build_metadata

EventName = car.CarEvent.EventName


class TestStartupAlert:
  def test_tested_branch(self, mocker):
    for branch, event in (("FrogPilot-Development-0.9.7", EventName.startupMaster), ("FrogPilot-Staging", EventName.startup)):
      mocker.patch.object(car_helpers, "get_build_metadata", return_value=dataclasses.replace(get_build_metadata(), channel=branch))

      assert car_helpers.get_startup_event(True, True, True) == event, branch
