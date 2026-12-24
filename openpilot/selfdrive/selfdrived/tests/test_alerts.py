import copy
import json
import os
import random

from unittest.mock import patch

from openpilot.common.test import OpenpilotTestCase
from openpilot.cereal import log
from opendbc.car.structs import car
from openpilot.cereal.messaging import SubMaster
from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.selfdrive.selfdrived.events import Alert, EVENT_NAME, EVENTS, ET, Events
from openpilot.selfdrive.selfdrived.alertmanager import AlertManager, set_offroad_alert
from openpilot.selfdrive.selfdrived.helpers import ExcessiveActuationType
from openpilot.selfdrive.selfdrived.state import StateMachine
from openpilot.selfdrive.test.process_replay.process_replay import CONFIGS
from openpilot.system.hardware.chestnut.status import ChestnutStatus
from openpilot.system.updated.updated import HOURS_NO_CONNECTIVITY_PROMPT, ROUTES_NO_CONNECTIVITY_MAX, Updater

AlertSize = log.SelfdriveState.AlertSize
EventName = log.OnroadEvent.EventName

OFFROAD_ALERTS_PATH = os.path.join(BASEDIR, "openpilot/selfdrive/selfdrived/alerts_offroad.json")

# TODO: add callback alerts
ALERTS = []
for event_types in EVENTS.values():
  for alert in event_types.values():
    ALERTS.append(alert)


class TestAlerts(OpenpilotTestCase):

  @classmethod
  def setup_class(cls):
    with open(OFFROAD_ALERTS_PATH) as f:
      cls.offroad_alerts = json.loads(f.read())

      # Create fake objects for callback
      cls.CS = car.CarState.new_message()
      cls.CP = car.CarParams.new_message()
      cfg = [c for c in CONFIGS if c.proc_name == 'selfdrived'][0]
      cls.sm = SubMaster(cfg.pubs)

  def get_refusal(self, event_name, sm, device_type):
    events = Events()
    events.add(event_name)
    with patch('openpilot.selfdrive.selfdrived.events.HARDWARE.get_device_type', return_value=device_type):
      alert, = events.create_alerts([ET.NO_ENTRY], [self.CP, self.CS, sm, False, 100, log.LongitudinalPersonality.standard])
    return alert.alert_text_1, alert.alert_text_2

  def test_events_defined(self):
    # Ensure all events in capnp schema are defined in events.py
    events = log.OnroadEvent.EventName.schema.enumerants

    for name, e in events.items():
      if not name.endswith("DEPRECATED"):
        fail_msg = f"{name} @{e} not in EVENTS"
        assert e in EVENTS.keys(), fail_msg

  def test_alert_sanity_check(self):
    for event_types in EVENTS.values():
      for event_type, a in event_types.items():
        # TODO: add callback alerts
        if not isinstance(a, Alert):
          continue

        if a.alert_size == AlertSize.none:
          assert len(a.alert_text_1) == 0
          assert len(a.alert_text_2) == 0
        elif a.alert_size == AlertSize.small:
          assert len(a.alert_text_1) > 0
          assert len(a.alert_text_2) == 0
        elif a.alert_size == AlertSize.mid:
          assert len(a.alert_text_1) > 0
          assert len(a.alert_text_2) > 0
        else:
          assert len(a.alert_text_1) > 0

        assert a.duration >= 0.

        if event_type not in (ET.WARNING, ET.PERMANENT, ET.PRE_ENABLE):
          assert a.creation_delay == 0.

  def test_offroad_alerts(self):
    params = Params()
    for a in self.offroad_alerts:
      # set the alert
      alert = copy.copy(self.offroad_alerts[a])
      set_offroad_alert(a, True)
      alert['extra'] = ''
      assert alert == params.get(a)

      # then delete it
      set_offroad_alert(a, False)
      assert params.get(a) is None

  def test_offroad_alerts_extra_text(self):
    params = Params()
    for i in range(50):
      # set the alert
      a = random.choice(list(self.offroad_alerts))
      alert = self.offroad_alerts[a]
      set_offroad_alert(a, True, extra_text="a"*i)

      written_alert = params.get(a)
      assert "a"*i == written_alert['extra']
      assert alert["text"] == written_alert['text']

  def test_process_not_running_not_shadowed(self):
    sm = SubMaster([c for c in CONFIGS if c.proc_name == 'selfdrived'][0].pubs)
    ms = log.ManagerState.new_message()
    ms.init('processes', 1)
    ms.processes[0].name = 'controlsd'
    ms.processes[0].shouldBeRunning = True
    ms.processes[0].running = False
    sm.data['managerState'] = ms.as_reader()
    cb_args = [self.CP, self.CS, sm, False, 100, log.LongitudinalPersonality.standard]

    for device_type in ('tizi', 'mici'):
      with patch('openpilot.selfdrive.selfdrived.events.HARDWARE.get_device_type', return_value=device_type):
        state_machine = StateMachine()
        am = AlertManager()
        events = Events()
        events.add(EventName.steerUnavailable)
        events.add(EventName.calibrationIncomplete)
        events.add(EventName.processNotRunning)
        state_machine.update(events)
        am.add_many(0, events.create_alerts(state_machine.current_alert_types, cb_args))
        am.process_alerts(0, set())
        assert am.current_alert.alert_type == "processNotRunning/permanent"
        assert am.current_alert.alert_text_1 == "Process Not Running"
        assert am.current_alert.alert_text_2 == "controlsd"

        # other refusals are just as important, so this one is alone
        events = Events()
        events.add(EventName.buttonEnable)
        events.add(EventName.processNotRunning)
        state_machine.update(events)
        am.add_many(1, events.create_alerts(state_machine.current_alert_types, cb_args))
        am.process_alerts(1, set())
        assert am.current_alert.alert_type == "processNotRunning/noEntry"
        assert {am.current_alert.alert_text_1, am.current_alert.alert_text_2} == {"Process Not Running", "controlsd"}

        ev_soft = Events()
        ev_soft.add(EventName.processNotRunning)
        am_soft = AlertManager()
        am_soft.add_many(0, ev_soft.create_alerts([ET.PERMANENT, ET.SOFT_DISABLE], cb_args))
        am_soft.process_alerts(0, set())
        assert am_soft.current_alert.alert_type == "processNotRunning/softDisable"

        ev_safety = Events()
        ev_safety.add(EventName.processNotRunning)
        ev_safety.add(EventName.aeb)
        am_safety = AlertManager()
        am_safety.add_many(0, ev_safety.create_alerts([ET.PERMANENT, ET.NO_ENTRY], cb_args))
        am_safety.process_alerts(0, set())
        assert am_safety.current_alert.alert_type == "aeb/permanent"

        empty_args = [self.CP, self.CS, self.sm, False, 100, log.LongitudinalPersonality.standard]
        no_entry, permanent = ev_soft.create_alerts([ET.NO_ENTRY, ET.PERMANENT], empty_args)
        assert no_entry.alert_size == AlertSize.mid and len(no_entry.alert_text_1) > 0 and len(no_entry.alert_text_2) > 0
        assert permanent.alert_size == AlertSize.small and permanent.alert_text_1 == "Process Not Running"

  def test_process_not_running_under_driver_monitoring(self):
    manager_state = log.ManagerState.new_message()
    manager_state.processes = [log.ManagerState.ProcessState.new_message(name="controlsd", shouldBeRunning=True, running=False)]
    sm = SubMaster(['driverMonitoringState', 'extrinsicsCalibration', 'managerState'])
    sm.data['managerState'] = manager_state.as_reader()

    for level, names in (("one", (EventName.driverDistracted1, EventName.driverUnresponsive1)),
                         ("two", (EventName.driverDistracted2, EventName.driverUnresponsive2)),
                         ("three", (EventName.driverDistracted3, EventName.driverUnresponsive3))):
      sm.data['driverMonitoringState'] = log.DriverMonitoringState.new_message(alertLevel=level).as_reader()
      for name in names:
        am = AlertManager()
        for frame, shown in enumerate(([name], [name, EventName.processNotRunning])):
          events = Events()
          for event in shown:
            events.add(event)
          am.add_many(frame, events.create_alerts([ET.PERMANENT], [self.CP, self.CS, sm, False, 100, log.LongitudinalPersonality.standard]))
          am.process_alerts(frame, set())
          assert am.current_alert.alert_type == f"{EVENT_NAME[name]}/{ET.PERMANENT}", (level, shown)

  def test_process_not_running_refusal_under_driver_monitoring(self):
    manager_state = log.ManagerState.new_message()
    manager_state.processes = [log.ManagerState.ProcessState.new_message(name="controlsd", shouldBeRunning=True, running=False)]
    sm = SubMaster(['driverMonitoringState', 'extrinsicsCalibration', 'managerState'])
    sm.data['managerState'] = manager_state.as_reader()

    for name in (EventName.driverDistracted1, EventName.driverUnresponsive1):
      pressed_before = (("none", [EventName.processNotRunning], [ET.PERMANENT, ET.NO_ENTRY]), ("one", [name, EventName.processNotRunning], [ET.PERMANENT]))
      pressed_during = (("one", [name, EventName.processNotRunning], [ET.PERMANENT]), ("one", [name, EventName.processNotRunning], [ET.PERMANENT, ET.NO_ENTRY]))
      for frames in (pressed_before, pressed_during):
        am = AlertManager()
        for frame, (level, shown, types) in enumerate(frames):
          sm.data['driverMonitoringState'] = log.DriverMonitoringState.new_message(alertLevel=level).as_reader()
          events = Events()
          for event in shown:
            events.add(event)
          am.add_many(frame, events.create_alerts(types, [self.CP, self.CS, sm, False, 100, log.LongitudinalPersonality.standard]))
          am.process_alerts(frame, set())
        assert am.current_alert.alert_type == f"{EVENT_NAME[name]}/{ET.PERMANENT}", frames

  def test_refusal_titles(self):
    manager_state = log.ManagerState.new_message()
    manager_state.processes = [log.ManagerState.ProcessState.new_message(name="controlsd", shouldBeRunning=True, running=False)]
    model = log.ModelDataV2.new_message()
    model.velocity.x = [5.]
    sm = SubMaster(['driverMonitoringState', 'managerState', 'modelV2', 'vehicleParameters'])
    sm.data['managerState'] = manager_state.as_reader()
    sm.data['modelV2'] = model.as_reader()

    for event_name, params, title, text in (
      (EventName.commIssue, {}, "Communication Issue Between Processes", "driverMonitoringState, managerState, modelV2, vehicleParameters"),
      (EventName.paramsdTemporaryError, {"angleOffsetValid": False, "angleOffsetDeg": 12.},
       "Steering misalignment detected", "Angle offset too high (Offset: 12.0°)"),
      (EventName.paramsdTemporaryError, {"steerRatioValid": False, "steerRatio": 25.},
       "Steer ratio mismatch", "Steering rack geometry may be off (Ratio: 25.0)"),
      (EventName.paramsdTemporaryError, {"stiffnessFactorValid": False, "stiffnessFactor": 5.},
       "Abnormal tire stiffness", "Check tires, pressure, or alignment (Factor: 5.0)"),
      (EventName.posenetInvalid, {}, "Posenet Speed Invalid", "Speed Error: -5.0 m/s"),
      (EventName.processNotRunning, {}, "Process Not Running", "controlsd")):
      sm.data['vehicleParameters'] = log.VehicleParameters.new_message(**params).as_reader()

      for device_type in ('tizi', 'mici'):
        assert self.get_refusal(event_name, sm, device_type) == (title, text), (title, device_type)

  def test_driver_monitoring_refusals(self):
    sm = SubMaster(['driverMonitoringState'])

    for state, reason, detail in (({}, "Pay Attention to Engage", "openpilot Unavailable"),
                                  ({"lockout": True, "lockoutMinutesRemaining": 1}, "Too Distracted", "1 minute Left"),
                                  ({"lockout": True, "lockoutMinutesRemaining": 5}, "Too Distracted", "5 minutes Left"),
                                  ({"lockout": True, "lockoutUntilRestart": True}, "Too Distracted", "Unavailable Until Restart")):
      sm.data['driverMonitoringState'] = log.DriverMonitoringState.new_message(**state).as_reader()

      assert self.get_refusal(EventName.tooDistracted, sm, 'tizi') == (detail, reason), state
      assert self.get_refusal(EventName.tooDistracted, sm, 'mici') == (reason, detail), state

  def test_offroad_alerts_extras(self, mocker):
    extras = {a: alert["extras"] for a, alert in self.offroad_alerts.items() if "extras" in alert}
    assert extras["Offroad_ExcessiveActuation"] == sorted(ExcessiveActuationType)

    params = Params()
    params.put("RouteCount", ROUTES_NO_CONNECTIVITY_MAX, block=True)
    params.put("UptimeOnroad", (HOURS_NO_CONNECTIVITY_PROMPT + 0.1) * 60 * 60, block=True)
    Updater().set_params(False, 1, None)
    assert params.get("Offroad_ConnectivityNeededPrompt")["extra"] == extras["Offroad_ConnectivityNeededPrompt"][-1]

    set_alert = mocker.Mock()
    for power in ({}, {"power_lost": True}, {"power_lost": True, "power_unavailable": True}, {"power_lost": True, "power_restored": True}):
      status = ChestnutStatus()
      vars(status).update(power, pcie_failed=True)
      status.update(True, "", [], False, False, None, None, set_alert)
    assert {c.args[2] for c in set_alert.call_args_list if c.args[0] == "Offroad_ChestnutPcieUnavailable"} == set(extras["Offroad_ChestnutPcieUnavailable"])
