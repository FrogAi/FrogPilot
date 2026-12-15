from opendbc.car import structs
from openpilot.cereal import custom

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.selfdrive.selfdrived.frogpilot_events import FrogPilotEvents

EventName = custom.FrogPilotOnroadEvent.OnroadEvent.EventName


class FrogPilotCarEvents:
  def __init__(self, CP: structs.CarParams):
    self.CP = CP

  def update(self, FPCS: custom.FrogPilotCarState):
    events = FrogPilotEvents()

    return events
