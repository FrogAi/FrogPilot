import cereal.messaging as messaging

from cereal import car, log
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD
from openpilot.system.hardware import HARDWARE

EventName = log.OnroadEvent.EventName


def test_process_not_running(monkeypatch):
  cases = (
    ("tici", "card", True),
    ("tici", "loggerd", False),
    ("tizi", "loggerd", True),
  )

  for device_type, process, expected in cases:
    monkeypatch.setattr(HARDWARE, "get_device_type", lambda device_type=device_type: device_type)
    selfdrived = SelfdriveD(CP=car.CarParams.new_message().as_reader())
    selfdrived.initialized = True

    manager_state = messaging.new_message("managerState")
    manager_state.managerState.processes = [{"name": process, "running": False, "shouldBeRunning": True}]
    selfdrived.sm.frame = 0
    selfdrived.sm.update_msgs(1, [manager_state.as_reader()])

    selfdrived.update_events(car.CarState.new_message().as_reader())

    assert (EventName.processNotRunning in selfdrived.events.names) == expected, (device_type, process)
