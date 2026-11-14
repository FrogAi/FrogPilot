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
from openpilot.selfdrive.selfdrived.events import Alert, EVENTS, ET, Events
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.selfdrive.test.process_replay.process_replay import CONFIGS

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
