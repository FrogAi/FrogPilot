import openpilot.cereal.messaging as messaging

from opendbc.car.structs import car
from openpilot.cereal import custom, log
from openpilot.common.hardware import HARDWARE
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.selfdrived.events import ET, Alert, AlertCallbackType, AlertSize, AlertStatus, AudibleAlert, EngagementAlert, Events, \
                                                  ImmediateDisableAlert, NoEntryAlert, NormalPermanentAlert, Priority, StartupAlert, VisualAlert, \
                                                  process_not_running_alert, soft_disable_alert

from openpilot.frogpilot.common import frogpilot_variables

EventName = custom.FrogPilotOnroadEvent.OnroadEvent.EventName


# get event name from enum
FROGPILOT_EVENT_NAME = {v: k for k, v in EventName.schema.enumerants.items()}


class FrogPilotCombinedEvents(Events):
  def __init__(self, *event_lists: Events):
    self.event_lists = event_lists

  def contains(self, event_type: str) -> bool:
    return any(events.contains(event_type) for events in self.event_lists)

  def create_alerts(self, event_types: list[str], callback_args=None):
    alerts = [alert for events in self.event_lists for alert in events.create_alerts(event_types, callback_args)]

    # A lost pedal's alerts take the place of comma's for the same CAN error
    replacements = {f"canError/{alert.event_type}": alert for alert in alerts if alert.alert_type.startswith("pedalLost/")}

    # A crash's alerts take the place of comma's for the same process
    replacements |= {f"processNotRunning/{alert.event_type}": alert for alert in alerts if alert.alert_type.startswith("openpilotCrashed/")}

    # Each goes in the spot of the one it replaces, since the first of two equal alerts shows
    return [replacements.get(alert.alert_type, alert) for alert in alerts if alert not in replacements.values()]


class FrogPilotEvents(Events):
  def __init__(self):
    self.events: list[int] = []
    self.static_events: list[int] = []
    self.event_counters = dict.fromkeys(FROGPILOT_EVENTS.keys(), 0)

  def contains(self, event_type: str) -> bool:
    return any(event_type in FROGPILOT_EVENTS.get(e, {}) for e in self.events)

  def create_alerts(self, event_types: list[str], callback_args=None):
    if callback_args is None:
      callback_args = []

    ret = []
    for e in self.events:
      types = FROGPILOT_EVENTS[e].keys()
      for et in event_types:
        if et in types:
          alert = FROGPILOT_EVENTS[e][et]
          if not isinstance(alert, Alert):
            alert = alert(*callback_args)

          if DT_CTRL * (self.event_counters[e] + 1) >= alert.creation_delay:
            alert.alert_type = f"{FROGPILOT_EVENT_NAME[e]}/{et}"
            alert.event_type = et

            # A sound only starts when it changes, so holding this one would silence comma's sleep warning, which uses it too
            if e == EventName.cruiseStillOn and DT_CTRL * self.event_counters[e] >= frogpilot_variables.CRUISE_STILL_ON_CHIME_TIME:
              alert.audible_alert = AudibleAlert.none

            ret.append(alert)
    return ret

  def to_msg(self):
    ret = []
    for event_name in self.events:
      event = custom.FrogPilotOnroadEvent.OnroadEvent.new_message()
      event.name = event_name
      for event_type in FROGPILOT_EVENTS.get(event_name, {}):
        setattr(event, event_type, True)
      ret.append(event)
    return ret


def cruise_still_on_alert(CP: car.CarParams, CS: car.CarState, sm: messaging.SubMaster, metric: bool, soft_disable_time: int, personality) -> Alert:
  # Never over driver monitoring, whose first alerts are also LOW
  if sm["driverMonitoringState"].alertLevel == log.DriverMonitoringState.AlertLevel.none:
    priority = Priority.LOW
  else:
    priority = Priority.LOWER

  return Alert(
    "Steer Now",
    "openpilot Is Off, but Cruise Is Still On",
    AlertStatus.userPrompt, AlertSize.mid,
    priority, VisualAlert.steerRequired, AudibleAlert.prompt, .1)


def openpilot_crashed_alert(permanent: bool = False) -> AlertCallbackType:
  def func(CP: car.CarParams, CS: car.CarState, sm: messaging.SubMaster, metric: bool, soft_disable_time: int, personality) -> Alert:
    alert = process_not_running_alert(permanent)(CP, CS, sm, metric, soft_disable_time, personality)
    alert.alert_text_1 = "openpilot crashed"
    alert.alert_text_2 = 'When parked, post the "Error Log" in the FrogPilot Discord!'

    return alert
  return func


FROGPILOT_EVENTS: dict[int, dict[str, Alert | AlertCallbackType]] = {
  EventName.bookmarkNotSaved: {
    ET.PERMANENT: NormalPermanentAlert("Bookmark Not Saved", '"Pause Drive Recording" is on', duration=3.),
  },

  EventName.cruiseStillOn: {
    ET.PERMANENT: cruise_still_on_alert,
  },

  EventName.dashcamCruiseOn: {
    ET.PERMANENT: NoEntryAlert("The car's cruise is on. You steer and brake.", alert_text_1="openpilot does not steer this car yet", keep_title=True),
  },

  EventName.openpilotCrashed: {
    ET.NO_ENTRY: openpilot_crashed_alert(),
    ET.PERMANENT: openpilot_crashed_alert(permanent=True),
    ET.SOFT_DISABLE: soft_disable_alert("openpilot crashed"),
  },

  EventName.pedalBrakeHold: {
    ET.NO_ENTRY: NoEntryAlert("Brake Hold Active"),
    ET.USER_DISABLE: EngagementAlert(AudibleAlert.disengage),
  },

  EventName.pedalFault: {
    ET.NO_ENTRY: NoEntryAlert("comma Pedal Fault: Check Connections"),
    ET.SOFT_DISABLE: soft_disable_alert("comma Pedal Fault: Check Connections"),
  },

  EventName.pedalLost: {
    ET.IMMEDIATE_DISABLE: ImmediateDisableAlert("No Signal From comma Pedal"),
    ET.PERMANENT: Alert(
      "No Signal From comma Pedal: Check Plugs",
      "",
      AlertStatus.normal, AlertSize.small,
      Priority.LOW, VisualAlert.none, AudibleAlert.none, 1., creation_delay=1.),
  },

  EventName.pedalMissing: {
    ET.PERMANENT: NormalPermanentAlert("No Signal From comma Pedal", "openpilot Unavailable This Drive"),
  },

  EventName.regenLimited: {
    ET.WARNING: Alert(
      "BRAKE!",
      "Not Enough Regen",
      AlertStatus.critical, AlertSize.full,
      Priority.HIGH, VisualAlert.fcw, AudibleAlert.warningSoft, 1., creation_delay=frogpilot_variables.REGEN_LIMITED_DELAY),
  },

  EventName.steeringOnly: {
    ET.PERMANENT: StartupAlert("openpilot only steers", "The car's cruise holds its speed. Brake for slower cars."),
  },
}


if HARDWARE.get_device_type() == "mici":
  FROGPILOT_EVENTS.update({
    EventName.pedalFault: {
      ET.NO_ENTRY: NoEntryAlert("comma Pedal Fault"),
      ET.SOFT_DISABLE: soft_disable_alert("comma Pedal Fault"),
    },
  })
