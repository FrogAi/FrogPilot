from openpilot.cereal import custom
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.selfdrived.events import Alert, AlertCallbackType, Events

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
    return [alert for events in self.event_lists for alert in events.create_alerts(event_types, callback_args)]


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


FROGPILOT_EVENTS: dict[int, dict[str, Alert | AlertCallbackType]] = {}
