from cereal import car, custom

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.selfdrive.controls.lib.frogpilot_events import FrogPilotEvents

EventName = custom.FrogPilotOnroadEvent.OnroadEvent.EventName


class FrogPilotCarEvents:
  def __init__(self, CP: car.CarParams):
    self.CP = CP

  def update(self, FPCS: custom.FrogPilotCarState):
    events = FrogPilotEvents()

    return events
