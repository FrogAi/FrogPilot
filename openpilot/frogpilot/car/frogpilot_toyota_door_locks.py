from opendbc.car import structs
from opendbc.car.can_definitions import CanData

GearShifter = structs.CarState.GearShifter

# What a repair shop's scan tool sends to the car's body computer
LOCK_DOORS = CanData(0x750, b"\x40\x05\x30\x11\x00\x80\x00\x00", 0)
UNLOCK_DOORS = CanData(0x750, b"\x40\x05\x30\x11\x00\x40\x00\x00", 0)


class FrogPilotDoorLocks:
  def __init__(self):
    self.parked = True

  def update(self, CS, frame, frogpilot_toggles):
    # A car ignores a door message in the same step as the one that keeps its radar off, which goes out when frame % 20 is 0
    if frame % 20 != 15 or CS.out.gearShifter == GearShifter.unknown or frogpilot_toggles is None:
      return []

    parked_prev = self.parked
    self.parked = CS.out.gearShifter == GearShifter.park

    if parked_prev and not self.parked and frogpilot_toggles.lock_doors:
      return [LOCK_DOORS]
    elif not parked_prev and self.parked and frogpilot_toggles.unlock_doors:
      return [UNLOCK_DOORS]
    else:
      return []
