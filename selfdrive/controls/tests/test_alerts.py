import copy
import json
import os
import random
from PIL import Image, ImageDraw, ImageFont

from cereal import log, car
from cereal.messaging import SubMaster
from openpilot.common.basedir import BASEDIR
from openpilot.common.params import Params
from openpilot.selfdrive.controls.lib.events import Alert, EVENT_NAME, EVENTS, ET, Events
from openpilot.selfdrive.controls.lib.alertmanager import AlertManager, set_offroad_alert
from openpilot.selfdrive.test.process_replay.process_replay import CONFIGS

AlertSize = log.ControlsState.AlertSize
EventName = car.CarEvent.EventName
VisualAlert = car.CarControl.HUDControl.VisualAlert

OFFROAD_ALERTS_PATH = os.path.join(BASEDIR, "selfdrive/controls/lib/alerts_offroad.json")

# TODO: add callback alerts
ALERTS = []
for event_types in EVENTS.values():
  for alert in event_types.values():
    ALERTS.append(alert)


class TestAlerts:

  @classmethod
  def setup_class(cls):
    with open(OFFROAD_ALERTS_PATH) as f:
      cls.offroad_alerts = json.loads(f.read())

      # Create fake objects for callback
      cls.CS = car.CarState.new_message()
      cls.CP = car.CarParams.new_message()
      cfg = [c for c in CONFIGS if c.proc_name == 'controlsd'][0]
      cls.sm = SubMaster(cfg.pubs)

  def _show(self, am, frame, names, event_types, driver_monitoring=(), processes=("plannerd",)):
    monitoring = Events()
    for name in driver_monitoring:
      monitoring.add(name)

    sm = SubMaster(['driverMonitoringState', 'liveCalibration', 'managerState'])
    sm.data['driverMonitoringState'] = log.DriverMonitoringState.new_message(events=monitoring.to_msg()).as_reader()
    stopped = [{'name': name, 'running': False, 'shouldBeRunning': True} for name in processes]
    sm.data['managerState'] = log.ManagerState.new_message(processes=stopped).as_reader()

    events = Events()
    for name in names:
      events.add(name)
    events.add_from_msg(sm['driverMonitoringState'].events)

    am.add_many(frame, events.create_alerts(event_types, [self.CP, self.CS, sm, False, 100, log.LongitudinalPersonality.standard]))
    return am.process_alerts(frame, set())

  def test_events_defined(self):
    # Ensure all events in capnp schema are defined in events.py
    events = car.CarEvent.EventName.schema.enumerants

    for name, e in events.items():
      if not name.endswith("DEPRECATED"):
        fail_msg = "%s @%d not in EVENTS" % (name, e)
        assert e in EVENTS.keys(), fail_msg

  # ensure alert text doesn't exceed allowed width
  def test_alert_text_length(self):
    font_path = os.path.join(BASEDIR, "selfdrive/assets/fonts")
    regular_font_path = os.path.join(font_path, "Inter-SemiBold.ttf")
    bold_font_path = os.path.join(font_path, "Inter-Bold.ttf")
    semibold_font_path = os.path.join(font_path, "Inter-SemiBold.ttf")

    max_text_width = 2160 - 300  # full screen width is usable, minus sidebar
    draw = ImageDraw.Draw(Image.new('RGB', (0, 0)))

    fonts = {
      AlertSize.small: [ImageFont.truetype(semibold_font_path, 74)],
      AlertSize.mid: [ImageFont.truetype(bold_font_path, 88),
                      ImageFont.truetype(regular_font_path, 66)],
    }

    for alert in ALERTS:
      if not isinstance(alert, Alert):
        alert = alert(self.CP, self.CS, self.sm, metric=False, soft_disable_time=100, personality=log.LongitudinalPersonality.standard)

      # for full size alerts, both text fields wrap the text,
      # so it's unlikely that they  would go past the max width
      if alert.alert_size in (AlertSize.none, AlertSize.full):
        continue

      for i, txt in enumerate([alert.alert_text_1, alert.alert_text_2]):
        if i >= len(fonts[alert.alert_size]):
          break

        font = fonts[alert.alert_size][i]
        left, _, right, _ = draw.textbbox((0, 0), txt, font)
        width = right - left
        msg = f"type: {alert.alert_type} msg: {txt}"
        assert width <= max_text_width, msg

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

  # the car's own take-the-wheel warning stays with driver monitoring
  def test_low_speed_visual_alert(self):
    alert = EVENTS[EventName.belowSteerSpeed][ET.WARNING](self.CP, self.CS, self.sm, metric=False, soft_disable_time=100, personality=None)

    assert alert.visual_alert == VisualAlert.none

    for event in (EventName.driverDistracted, EventName.driverUnresponsive, EventName.promptDriverDistracted, EventName.promptDriverUnresponsive):
      assert EVENTS[event][ET.PERMANENT].visual_alert == VisualAlert.steerRequired, event

  def test_paramsd_invalid(self):
    cases = (
      ({"angleOffsetDeg": 12.3, "angleOffsetValid": False}, "Steering misalignment detected", "Angle offset too high (Offset: 12.3°)"),
      ({"steerRatio": 40., "steerRatioValid": False}, "Steer ratio mismatch", "Steering rack geometry may be off (Ratio: 40.0)"),
      ({"stiffnessFactor": 5.1, "stiffnessFactorValid": False}, "Abnormal tire stiffness", "Check tires, pressure, or alignment (Factor: 5.1)"),
      ({"angleOffsetAverageValid": False}, "openpilot Unavailable", "paramsd Temporary Error"),
    )

    for fields, text_1, text_2 in cases:
      sm = {"liveParameters": log.LiveParametersData.new_message(**fields)}
      alert = EVENTS[car.CarEvent.EventName.paramsdTemporaryError][ET.NO_ENTRY](self.CP, self.CS, sm, metric=False, soft_disable_time=100, personality=None)

      assert (alert.alert_text_1, alert.alert_text_2) == (text_1, text_2)

  def test_offroad_alerts(self):
    params = Params()
    for a in self.offroad_alerts:
      # set the alert
      alert = copy.copy(self.offroad_alerts[a])
      set_offroad_alert(a, True)
      alert['extra'] = ''
      assert json.dumps(alert) == params.get(a, encoding='utf8')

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

      written_alert = json.loads(params.get(a, encoding='utf8'))
      assert "a"*i == written_alert['extra']
      assert alert["text"] == written_alert['text']

  def test_process_not_running_not_shadowed(self):
    am = AlertManager()
    alert = self._show(am, 0, [EventName.steerUnavailable, EventName.calibrationIncomplete, EventName.processNotRunning], [ET.PERMANENT])
    assert alert.alert_type == "processNotRunning/permanent"
    assert (alert.alert_text_1, alert.alert_text_2) == ("Process Not Running", "plannerd")

    # other refusals are just as important, so this one is alone
    alert = self._show(am, 1, [EventName.processNotRunning], [ET.PERMANENT, ET.NO_ENTRY])
    assert alert.alert_type == "processNotRunning/noEntry"
    assert (alert.alert_text_1, alert.alert_text_2) == ("Process Not Running", "plannerd")

    alert = self._show(AlertManager(), 0, [EventName.processNotRunning], [ET.PERMANENT, ET.SOFT_DISABLE])
    assert alert.alert_type == "processNotRunning/softDisable"

    alert = self._show(AlertManager(), 0, [EventName.processNotRunning, EventName.stockAeb], [ET.PERMANENT, ET.NO_ENTRY])
    assert alert.alert_type == "stockAeb/permanent"

    alert = self._show(AlertManager(), 0, [EventName.processNotRunning], [ET.PERMANENT], processes=())
    assert alert.alert_size == AlertSize.small and alert.alert_text_1 == "Process Not Running"

    alert = self._show(AlertManager(), 0, [EventName.processNotRunning], [ET.NO_ENTRY], processes=())
    assert alert.alert_size == AlertSize.mid and len(alert.alert_text_1) > 0 and len(alert.alert_text_2) > 0

  def test_process_not_running_under_driver_monitoring(self):
    for name in (EventName.preDriverDistracted, EventName.preDriverUnresponsive, EventName.promptDriverDistracted, EventName.promptDriverUnresponsive,
                 EventName.driverDistracted, EventName.driverUnresponsive):
      am = AlertManager()
      for frame, shown in enumerate(([], [EventName.processNotRunning])):
        alert = self._show(am, frame, shown, [ET.PERMANENT], driver_monitoring=[name])
        assert alert.alert_type == f"{EVENT_NAME[name]}/{ET.PERMANENT}", shown

  def test_process_not_running_refusal_under_driver_monitoring(self):
    pressed = [ET.PERMANENT, ET.NO_ENTRY]
    for name in (EventName.preDriverDistracted, EventName.preDriverUnresponsive):
      pressed_before = (([], pressed), ([name], [ET.PERMANENT]))
      pressed_during = (([name], [ET.PERMANENT]), ([name], pressed))
      for frames in (pressed_before, pressed_during):
        am = AlertManager()
        for frame, (driver_monitoring, event_types) in enumerate(frames):
          alert = self._show(am, frame, [EventName.processNotRunning], event_types, driver_monitoring=driver_monitoring)
        assert alert.alert_type == f"{EVENT_NAME[name]}/{ET.PERMANENT}", frames

    am = AlertManager()
    pressed_twice = (([], pressed), ([EventName.tooDistracted], [ET.PERMANENT]), ([EventName.tooDistracted], pressed))
    for frame, (driver_monitoring, event_types) in enumerate(pressed_twice):
      alert = self._show(am, frame, [EventName.processNotRunning], event_types, driver_monitoring=driver_monitoring)
    assert alert.alert_type == "tooDistracted/noEntry"
