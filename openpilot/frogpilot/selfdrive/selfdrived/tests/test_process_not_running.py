import openpilot.cereal.messaging as messaging

from unittest.mock import patch

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.hardware import HARDWARE
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

EventName = log.OnroadEvent.EventName


class TestProcessNotRunning(OpenpilotTestCase):
  def test_process_not_running(self):
    for device_type, process, expected in (("tici", "card", True), ("tici", "loggerd", False), ("tizi", "loggerd", True)):
      with patch.object(HARDWARE, "get_device_type", return_value=device_type):
        selfdrived = SelfdriveD(car.CarParams.new_message().as_reader())

      selfdrived.initialized = True

      manager_state = messaging.new_message("managerState")
      manager_state.managerState.processes = [{"name": process, "running": False, "shouldBeRunning": True}]
      selfdrived.sm.frame = 0
      selfdrived.sm.update_msgs(1, [manager_state.as_reader()])

      selfdrived.update_events(car.CarState.new_message().as_reader())

      assert (EventName.processNotRunning in selfdrived.events.names) == expected, (device_type, process)
