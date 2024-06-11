import numpy as np

from collections import deque

from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car.gm.values import CRUISE_ACCEL_MIN, PEDAL_MAX, CruiseButtons
from openpilot.selfdrive.car.interfaces import ACCEL_MAX

from openpilot.frogpilot.selfdrive.car.tunes import frogpilot_tune_utilities

CRUISE_ACCEL_MAX = 1.2      # m/s^2, the most openpilot asks a Bolt's own cruise for. The hardest two real ones were seen speeding up is 1.01 and 1.24
CRUISE_KI_V = [0.05]        # openpilot's integral gain. In simulation 0.1 ends more drives in a hit, and 0 leaves the car short of the set speed
CRUISE_RESPONSE_TIME = 2.3  # s, how long a Bolt's own cruise takes to act on a new set speed. 1.4 to 2 on a real Bolt, raised to settle sooner in simulation
LOWER_SET_SPEED_GAP = 0.5   # mph or km/h over the target before a press down. In simulation 1 presses less, but settles slower and keeps less room
RAISE_SET_SPEED_GAP = 1.    # mph or km/h under the target before a press up. In simulation 0.5 flips between the buttons far more in steady driving

EXTRA_BRAKING_POWER = 2.  # How sharply the extra braking grows with the share of the regen openpilot asks for. In simulation 1 is felt in gentle slowing too

ACCEL_PER_PEDAL_MIN = ACCEL_MAX / PEDAL_MAX  # m/s^2, the least the whole pedal can count for, so a wrong reading near 0 can't throw it
PEDAL_DELAY_MAX = 0.3                        # s, the longest a Bolt may take to read its pedal: 0.1 on a real one, and 0.2 more so a later one can't surge
PEDAL_GAP = 0.034                            # How far past a Bolt's own reading openpilot sets its pedal, until that's read. 0.018 to 0.034 on three real ones
PEDAL_POSITION_MIN = 5 / 254                 # How far down the pedal has to be to tell its gap and what it's worth, since the car counts it in 254 steps
PEDAL_POWER_START = 319.                     # m^2/s^3, the pedal's worth times (speed + PEDAL_SPEED) until it's first read. 304 to 334 on four real Bolts
PEDAL_READING_SCALE = 1.15                   # How much more a Bolt reads its pedal moving than openpilot moves it, 1.09, 1.16, and 1.2 on three real ones
PEDAL_SPEED = 18.                            # m/s, added to the speed: the faster the car, the less the pedal counts for. 17 to 19 on four real Bolts

A_EGO_DELAY = 0.2               # s, how far openpilot's own acceleration trails the motor, measured at about 0.18 on five real Bolts
CREEP_SPEED = 1.35              # m/s, under this a Bolt in one-pedal driving gives less than it asks its motor for, measured on four real ones
MOTOR_ACCEL_PER_COUNT = 0.0037  # m/s^2, how much each count of the motor's torque speeds up or slows down a Bolt, 0.0035 to 0.0039 on eight real ones
MOTOR_DELAY = 0.07              # s, how long the motor's answer to the pedal takes to show, 0.045 measured on two real Bolts and up to 0.025 for its message

CORRECTION_MAX = 1.5  # m/s^2, as in comma's Toyota code. The most hills and wind can add or take off, and the furthest the motor's two readings count apart

DT_PEDAL = DT_CTRL * 4

MOTOR_TARGET_TIME = MOTOR_DELAY + DT_PEDAL  # s, how fast the pedal makes up what the motor is short of: the wait for an answer (Skogestad's SIMC)


class FrogPilotPedalController:
  def __init__(self, actuator_delay):
    self.load = 0.
    self.moving_time = 0.
    self.pedal_gap = 0.
    self.target = 0.

    self.actuator_delay = actuator_delay

    self.motor_delay = [FirstOrderFilter(0., A_EGO_DELAY / 2, DT_PEDAL) for _ in range(2)]

    self.pushes = deque(maxlen=round(PEDAL_DELAY_MAX / DT_PEDAL))

    self.outside_accel = FirstOrderFilter(0., actuator_delay, DT_PEDAL)
    self.pedal_power = FirstOrderFilter(PEDAL_POWER_START, actuator_delay, DT_PEDAL)

  def reset(self):
    self.pushes.clear()

  def update(self, CC, CS):
    pedal_position = CS.pedal_position / PEDAL_READING_SCALE
    pedal_speed = CS.out.vEgo + PEDAL_SPEED
    target = get_motor_target(CC.actuators.accel, self.load, CS)

    # Each pedal sent is kept as its push, since the same pedal pushes less the faster the car goes
    if not self.pushes:
      self.pedal_gap = PEDAL_GAP
      self.pushes.append((pedal_position + self.pedal_gap) / pedal_speed)
      self.target = CS.motor_accel_request

    # The push the car has is one of those sent lately, which also tells its pedal's gap
    car_push = np.clip((pedal_position + self.pedal_gap) / pedal_speed, min(self.pushes), max(self.pushes))

    if CS.pedal_position > PEDAL_POSITION_MIN:
      accel_per_pedal = max((CS.motor_accel_request - CS.motor_accel_floor) / pedal_position, ACCEL_PER_PEDAL_MIN)
      self.pedal_gap = car_push * pedal_speed - pedal_position
      self.pedal_power.update(accel_per_pedal * pedal_speed)

    # What the car asks its motor for comes sooner than its torque, but isn't what it gives at a creep
    if CS.out.vEgo < CREEP_SPEED:
      change = 0.
      given = np.clip(CS.motor_accel, CS.motor_accel_request - CORRECTION_MAX, CS.motor_accel_request + CORRECTION_MAX)
    else:
      change = max(target, CS.motor_accel_floor) - max(self.target, CS.motor_accel_floor)
      given = np.clip(CS.motor_accel_request, CS.motor_accel - CORRECTION_MAX, CS.motor_accel + CORRECTION_MAX)

    self.target = target

    # What was sent since the push the car has counts as given, so it isn't sent twice
    push = self.pushes[-1]
    given += (push - car_push) * self.pedal_power.x

    # The push moves right away by what the target changed, and then by a share of what the motor is still short of after that
    change += (target - given - change) * DT_PEDAL / MOTOR_TARGET_TIME
    pedal = float(np.clip((push + change / self.pedal_power.x) * pedal_speed, 0., PEDAL_MAX))
    self.pushes.append(pedal / pedal_speed)

    return pedal

  # Runs while the driver drives too, since the car's own acceleration still shows their last push for a moment after openpilot takes over
  def update_load(self, CC, CS):
    accel_due_to_pitch = 0.
    if len(CC.orientationNED) == 3:
      accel_due_to_pitch = frogpilot_tune_utilities.get_accel_due_to_pitch(CC.orientationNED[1])

    # Read by both, so a stuck one can't pass for a wind. At a creep the motor gives less than it's asked for, so only its torque counts
    if CS.out.vEgo < CREEP_SPEED:
      motor_accels = np.array([CS.motor_accel, CS.motor_accel])
    else:
      motor_accels = np.array([CS.motor_accel, CS.motor_accel_request])

    motor_accels = self.motor_delay[1].update(self.motor_delay[0].update(motor_accels))

    self.moving_time += DT_PEDAL

    if CS.out.standstill:
      self.moving_time = 0.
      self.outside_accel.x = 0.
    # As the wheels start to turn, openpilot's own acceleration overshoots for a moment, which would pass for a push from outside
    elif self.moving_time > self.actuator_delay and not CS.out.brakePressed:
      # What the car does beyond its motor's push and the slope is the drag, the wind, and what the slope reading misses
      car_accel = CS.out.aEgo + accel_due_to_pitch
      self.outside_accel.update(np.clip(car_accel - np.clip(car_accel, motor_accels.min(), motor_accels.max()), -CORRECTION_MAX, CORRECTION_MAX))

    self.load = accel_due_to_pitch - self.outside_accel.x


def get_cruise_button(accel, speed, set_speed, lowest_set_speed, ms_to_cruise_unit):
  target_set_speed = max(lowest_set_speed, speed + np.clip(accel, CRUISE_ACCEL_MIN, CRUISE_ACCEL_MAX) * CRUISE_RESPONSE_TIME * ms_to_cruise_unit)

  if set_speed >= target_set_speed + LOWER_SET_SPEED_GAP:
    return CruiseButtons.DECEL_SET

  if set_speed <= target_set_speed - RAISE_SET_SPEED_GAP:
    return CruiseButtons.RES_ACCEL

  return None


def get_motor_target(accel, load, CS):
  if accel > 0. and CS.out.standstill:
    # Pull away at least as hard as the car creeps by itself, since openpilot starts off gently
    accel = max(accel, CS.motor_accel_floor)
  elif accel < 0. and CS.out.vEgo >= CREEP_SPEED:
    # Regen can't brake harder later, so the more of what's left of it openpilot asks for, the more the car adds. At a creep the floor doesn't tell what's left
    accel += accel * (accel / min(accel, CS.motor_accel_floor - load)) ** EXTRA_BRAKING_POWER

  return accel + load
