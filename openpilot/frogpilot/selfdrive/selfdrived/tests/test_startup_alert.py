import dataclasses

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from openpilot.common.version import get_build_metadata
from openpilot.selfdrive.selfdrived import selfdrived

EventName = log.OnroadEvent.EventName


class TestStartupAlert(OpenpilotTestCase):
  def test_branches(self, mocker):
    CP = car.CarParams.new_message(brand="honda").as_reader()

    for branch, startup_event in (("FrogPilot-Development-1.0", EventName.startupMaster), ("FrogPilot-Testing", EventName.startup)):
      mocker.patch.object(selfdrived, "get_build_metadata", return_value=dataclasses.replace(get_build_metadata(), channel=branch))

      assert selfdrived.SelfdriveD(CP).startup_event == startup_event, branch
