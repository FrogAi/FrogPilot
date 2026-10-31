import pytest

import cereal.messaging as messaging

from cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import DT_DMON
from openpilot.selfdrive.monitoring.helpers import DRIVER_MONITOR_SETTINGS, DriverMonitoring
from openpilot.selfdrive.monitoring.test_monitoring import DISTRACTED_SECONDS_TO_ORANGE, DISTRACTED_SECONDS_TO_RED, EventName, msg_ATTENTIVE, msg_DISTRACTED
from openpilot.system.manager import manager


def watch_driver(driver_monitoring, msg, seconds, engaged):
  for _ in range(int(seconds / DT_DMON)):
    driver_monitoring._update_states(msg, [0, 0, 0], 20, engaged)
    driver_monitoring._update_events(False, engaged, False, False, 20)

  return driver_monitoring.current_events.names


def test_always_on():
  always_on = DriverMonitoring(always_on=True)

  assert EventName.tooDistracted in watch_driver(always_on, msg_DISTRACTED, DISTRACTED_SECONDS_TO_ORANGE, False)
  assert EventName.tooDistracted not in watch_driver(DriverMonitoring(always_on=True), msg_ATTENTIVE, 1, False)


def test_ignition(mocker):
  dmonitoringd = mocker.Mock(get_process_state_msg=log.ManagerState.ProcessState.new_message, proc=None)
  mocker.patch.object(manager, "ensure_running")
  mocker.patch.object(manager, "managed_processes", {"dmonitoringd": dmonitoringd})

  params = Params()

  # "Force Drive State" ends and starts the drive, then the car is turned off and on
  steps = iter([(True, True), (False, True), (True, True), (False, False), (True, True)])
  lockouts = []
  restarts = []

  def update(sm, timeout):
    lockouts.append(params.get_bool("DriverTooDistracted"))
    restarts.append(dmonitoringd.stop.call_count)
    if len(lockouts) == 2:
      params.put_bool("DriverTooDistracted", True)

    started, ignition = next(steps)

    device_state = messaging.new_message("deviceState")
    device_state.deviceState.started = started

    panda_states = messaging.new_message("pandaStates", 1)
    panda_states.pandaStates[0].ignitionLine = ignition
    panda_states.pandaStates[0].pandaType = log.PandaState.PandaType.tres

    sm.update_msgs(0., [device_state.as_reader(), panda_states.as_reader()])

  mocker.patch.object(messaging.SubMaster, "update", autospec=True, side_effect=update)

  with pytest.raises(StopIteration):
    manager.manager_thread()

  assert lockouts == [False, False, True, True, True, False]
  assert restarts == [0, 1, 1, 1, 1, 2]


def test_lockout():
  locked_out = DriverMonitoring()
  seconds_to_lockout = DISTRACTED_SECONDS_TO_RED + locked_out.settings._MAX_TERMINAL_DURATION * DT_DMON

  assert EventName.tooDistracted in watch_driver(locked_out, msg_DISTRACTED, seconds_to_lockout, True)

  locked_out.params.wait_for_pending_writes()

  assert EventName.tooDistracted in watch_driver(DriverMonitoring(), msg_ATTENTIVE, 1, False)


def test_red_alert_count():
  for _ in range(DRIVER_MONITOR_SETTINGS()._MAX_TERMINAL_ALERTS):
    assert EventName.tooDistracted not in watch_driver(DriverMonitoring(), msg_ATTENTIVE, 1, True)

    restarted = DriverMonitoring()
    watch_driver(restarted, msg_DISTRACTED, DISTRACTED_SECONDS_TO_RED + 1, True)
    restarted.params.wait_for_pending_writes()

  assert EventName.tooDistracted in watch_driver(DriverMonitoring(), msg_ATTENTIVE, 1, False)


def test_red_alert_time():
  seconds_to_lockout = DRIVER_MONITOR_SETTINGS()._MAX_TERMINAL_DURATION * DT_DMON

  for _ in range(2):
    assert EventName.tooDistracted not in watch_driver(DriverMonitoring(), msg_ATTENTIVE, 1, True)

    restarted = DriverMonitoring()
    watch_driver(restarted, msg_DISTRACTED, DISTRACTED_SECONDS_TO_RED + seconds_to_lockout / 2 + 1, True)
    restarted.params.wait_for_pending_writes()

  assert EventName.tooDistracted in watch_driver(DriverMonitoring(), msg_ATTENTIVE, 1, False)
