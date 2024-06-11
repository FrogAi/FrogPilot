from openpilot.common.realtime import DT_CTRL

from openpilot.frogpilot.common import frogpilot_variables

# What a tap and a hold change the set speed by under each ALLOW_LONG_PRESS, measured on real drives, apart from TAP_5_HOLD_5's hold, which is from comma's DBC
TAP_1_HOLD_1 = 3
TAP_1_HOLD_5 = 1
TAP_5_HOLD_5 = 2


class FrogPilotCruisePress:
  def __init__(self, direction):
    self.can_be_hold = False

    self.frames = 0

    self.start_speed = 0.0

    self.direction = direction

  def is_hold(self):
    return self.can_be_hold and self.frames * DT_CTRL > frogpilot_variables.CRUISE_HOLD_DELAY

  def update(self, pressed, set_speed, cruise_on):
    if not pressed:
      self.frames = 0

      return False

    if self.frames == 0:
      self.can_be_hold = cruise_on

      self.start_speed = set_speed

    tapped = self.can_be_hold and not self.is_hold() and set_speed != self.start_speed

    if tapped:
      self.can_be_hold = False

    self.frames += 1

    return tapped and self.direction * (set_speed - self.start_speed) > 1


class FrogPilotReverseCruise:
  def __init__(self):
    self.car_listens = False

    self.cruise_on_frames = 0

    self.accel_press = FrogPilotCruisePress(1)
    self.decel_press = FrogPilotCruisePress(-1)

  def update(self, CS, frogpilot_toggles):
    if frogpilot_toggles is None or not frogpilot_toggles.reverse_cruise_increase:
      return TAP_1_HOLD_5

    if CS.out.cruiseState.enabled:
      self.cruise_on_frames += 1
    else:
      self.cruise_on_frames = 0

    cruise_on = self.cruise_on_frames * DT_CTRL > frogpilot_variables.CRUISE_ON_DELAY

    # Some cars take TAP_5_HOLD_5 for TAP_1_HOLD_5, and TAP_1_HOLD_1 would leave those without a step of 5
    self.car_listens |= self.accel_press.update(CS.accel_button, CS.cluster_set_speed, cruise_on)
    self.car_listens |= self.decel_press.update(CS.decel_button, CS.cluster_set_speed, cruise_on)

    if self.car_listens and (self.accel_press.is_hold() or self.decel_press.is_hold()):
      return TAP_1_HOLD_1

    return TAP_5_HOLD_5
