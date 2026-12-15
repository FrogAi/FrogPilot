from collections import deque
from types import SimpleNamespace

from opendbc.car.common.filter_simple import FirstOrderFilter
from opendbc.car.gm.values import CAR, CRUISE_ACCEL_MIN, PEDAL_ACCEL_MIN, CanBus, CruiseButtons
from opendbc.car.interfaces import ACCEL_MIN
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.car.tunes.frogpilot_gm_tune import DT_PEDAL, MOTOR_ACCEL_PER_COUNT, PEDAL_GAP, PEDAL_READING_SCALE, FrogPilotPedalController
from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_COMMAND_ADDRESS, cc_long_car, decode, pedal_car, sent_to
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params
from openpilot.opgm.selfdrive.controls.tests.test_gm_fcw import CAR_SPEED, STEADY_LEAD_SPEED, approach

DRIVER_TORQUE_REQUEST_ADDRESS = 0x1c5
MOTOR_TORQUE_ADDRESS = 0xd3

ACTUATOR_DELAY = 0.5  # s, a pedal Bolt's longitudinalActuatorDelay
PLAN_SPEED_TIME = 2.  # s, how slowly the planner's own speed follows the car's


def receive(car, address, frame):
  frames = [message for message in car.bus_frames() if message[0] != address]

  car.CI.update([(car.nanos + 10_000_000, [*frames, (address, bytes.fromhex(frame), CanBus.POWERTRAIN)])])


# Answers its pedal as late as real ones do, at one speed
class SimpleBolt:
  def __init__(self, speed, floor=-1.5, frames_late=0):
    self.accel_per_pedal = 10.
    self.motor_share = 1.
    self.wind = 0.

    self.pedal_gap = PEDAL_GAP
    self.reading_scale = PEDAL_READING_SCALE

    self.a_ego = [FirstOrderFilter(0., 0.1, DT_PEDAL) for _ in range(2)]
    self.motor = FirstOrderFilter(0., 0.05, DT_PEDAL)

    self.controller = FrogPilotPedalController(ACTUATOR_DELAY)

    pedal = max(-floor / self.accel_per_pedal, 0.)

    self.pedals = deque([pedal + self.pedal_gap] * (frames_late + 1), maxlen=frames_late + 1)

    self.CC = SimpleNamespace(actuators=SimpleNamespace(accel=0.), orientationNED=[])
    self.CS = SimpleNamespace(motor_accel=0., motor_accel_floor=floor, motor_accel_request=0., pedal_position=pedal * PEDAL_READING_SCALE,
                              out=SimpleNamespace(aEgo=0., brakePressed=False, standstill=speed == 0., vEgo=speed))

  def drive(self, accel, seconds):
    accels = []
    for _ in range(round(seconds / DT_PEDAL)):
      self.CC.actuators.accel = accel
      self.controller.update_load(self.CC, self.CS)
      self.press(self.controller.update(self.CC, self.CS))

      accels.append(self.CS.out.aEgo)

    return accels

  def press(self, pedal):
    self.pedals.append(pedal)

    pedal_position = max(self.pedals[0] - self.pedal_gap, 0.)
    self.CS.motor_accel_request = self.CS.motor_accel_floor + self.accel_per_pedal * pedal_position
    self.CS.pedal_position = pedal_position * self.reading_scale

    self.CS.motor_accel = self.motor.update(self.CS.motor_accel_request * self.motor_share)

    if not self.CS.out.standstill:
      self.CS.out.aEgo = self.a_ego[1].update(self.a_ego[0].update(self.CS.motor_accel - self.wind))


class TestGMCruiseButtons(OpenpilotTestCase):
  @parameterized.expand([
    (-0.5, 98.63, 95., [CruiseButtons.DECEL_SET]),
    (-0.5, 98.65, 95., []),
  ])
  def test_kph(self, accel, speed, set_speed, presses):
    car = cc_long_car()
    car.set_cruise_kph(speed, set_speed)

    assert [button for _, button in car.press(1, accel)] == presses

  @parameterized.expand([
    (-3., 61.12, 57., [CruiseButtons.DECEL_SET]),
    (-3., 61.14, 57., []),
    (-0.5, 60.56, 57., []),
    (-0.5, 60.58, 57., [CruiseButtons.RES_ACCEL]),
    (0., 59.49, 60., [CruiseButtons.DECEL_SET]),
    (0., 59.51, 60., []),
    (0., 60.99, 60., []),
    (0., 61.01, 60., [CruiseButtons.RES_ACCEL]),
    (2., 54.82, 60., []),
    (2., 54.84, 60., [CruiseButtons.RES_ACCEL]),
  ])
  def test_target_set_speed(self, accel, speed, set_speed, presses):
    car = cc_long_car()
    car.set_cruise(speed, set_speed)

    assert [button for _, button in car.press(1, accel)] == presses


class TestGMFullRegen(OpenpilotTestCase):
  def test_plan_speed(self):
    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True), STEADY_LEAD_SPEED)

    # The plan keeps counting on PEDAL_ACCEL_MIN during the warning, which can't put its speed further under the car's than this
    assert min(speeds[0] for _, speeds, *_ in plans) > CAR_SPEED + PEDAL_ACCEL_MIN * PLAN_SPEED_TIME

  @parameterized.expand([(False, True, ACCEL_MIN), (True, False, CRUISE_ACCEL_MIN)])
  def test_warning(self, alpha_long, pedal, expected_accel):
    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long, pedal=pedal), STEADY_LEAD_SPEED)

    assert {round(accel, 5) for fcw, _, accel, _ in plans if fcw} == {expected_accel}


class TestGMPedalController(OpenpilotTestCase):
  # In one-pedal driving a creeping Bolt's motor gives less than the car asks it for
  def test_creep(self):
    car = SimpleBolt(1., floor=0.)
    car.motor_share = 0.7
    car.drive(0.5, 5.)

    self.assertAlmostEqual(car.CS.out.aEgo, 0.5, delta=0.05)

  # The more of the regen that's left openpilot asks for, the more the car adds, but not at a creep. The wind from behind leaves less of it
  @parameterized.expand([(1., -1.), (20., -1.25)])
  def test_extra_braking(self, speed, given):
    car = SimpleBolt(speed, floor=-2.5)
    car.wind = -0.5
    car.drive(-1., 20.)

    self.assertAlmostEqual(car.CS.out.aEgo, given, delta=0.01)

  # After a climb that took all the pedal, the car mustn't surge
  def test_full_pedal(self):
    car = SimpleBolt(30.)
    car.accel_per_pedal = 5.
    car.wind = 1.5
    car.drive(1.2, 20.)
    assert car.pedals[-1] == 0.65

    car.drive(0., 0.5)

    assert max(car.drive(0., 3.)) < 0.1

  # What was asked for under the motor's floor doesn't have to be made up first, or come back at once. At rest the pedal doesn't tell its gap
  def test_full_regen_release(self):
    car = SimpleBolt(20.)
    car.drive(-3.5, 10.)
    assert car.pedals[-1] == 0.

    car.drive(0., DT_PEDAL)

    assert 0.15 < car.pedals[-1] < 0.2

    car.drive(0., 0.4)

    self.assertAlmostEqual(car.CS.motor_accel_request, 0., delta=0.05)

  # Holding a push takes more pedal as the car gains speed, which isn't more push on its way
  def test_gaining_speed(self):
    car = SimpleBolt(2., frames_late=5)

    for _ in range(150):
      car.accel_per_pedal = 319. / (car.CS.out.vEgo + 18.)  # measured on real Bolts
      car.drive(2., DT_PEDAL)
      car.CS.out.vEgo += car.CS.out.aEgo * DT_PEDAL

    self.assertAlmostEqual(car.CS.motor_accel_request, 2., delta=0.03)

  # The car's traction control can hold its motor back, and once it lets go the car mustn't surge
  def test_held_back_motor(self):
    car = SimpleBolt(20.)
    car.drive(1., 1.)

    car.motor_share = 0.
    car.drive(1., 2.)

    car.motor_share = 1.

    assert max(car.drive(1., 3.)) < 1.05

  # What's still on its way to a car that answers late isn't sent again
  def test_late_answer(self):
    car = SimpleBolt(20., frames_late=5)
    car.drive(-3.5, 10.)

    assert max(car.drive(0.5, 3.)) < 0.6

  @parameterized.expand([(-4., 0.), (6., 0.65)])
  def test_limits(self, accel, pedal):
    car = pedal_car()
    car.v_ego = 20.

    *_, message = sent_to(car.run(200, accel=accel, enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS)

    command = decode(message)

    if pedal > 0.:
      self.assertAlmostEqual(command["GAS_COMMAND"], pedal * 255., delta=0.07)
      self.assertAlmostEqual(command["GAS_COMMAND2"], pedal * 255., delta=0.13)
    else:
      assert not any(message[2][:4])

    assert command["ENABLE"] == (pedal > 0.)

  # A pedal that reads too low looks as if more of the braking were still on its way, which mustn't hold it back for long
  def test_low_pedal_reading(self):
    car = SimpleBolt(20., frames_late=2)
    car.reading_scale *= 2 / 3
    car.drive(0., 3.)

    for step in range(25):
      car.drive(step * -0.04, DT_PEDAL)

    car.drive(-1., 0.4)

    assert car.CS.motor_accel_request < -1.08

  # Frames from real Bolts, the last one past what 11 bits hold
  @parameterized.expand([("2ad5", -1.1063), ("2b7c", -0.4884), ("2c00", 0.), ("2d53", 1.2543), ("3029", 3.9405)])
  def test_motor_torque(self, frame, motor_accel):
    car = pedal_car()

    receive(car, MOTOR_TORQUE_ADDRESS, frame)

    self.assertAlmostEqual(car.CI.CS.motor_accel, motor_accel, places=4)

  def test_no_integral(self):
    assert not any(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True).longitudinalTuning.kiV)

  # No two Bolts read the pedal the same, and in a slow change it moves too little for one fixed gap to tell which one the car has
  def test_pedal_gap(self):
    car = SimpleBolt(20.)
    car.pedal_gap = 0.05
    car.drive(0.2, 5.)

    for step in range(250):
      car.drive(0.2 + step * 0.004, DT_PEDAL)

    self.assertAlmostEqual(car.CS.out.aEgo, 1.2, delta=0.04)

  # What the pedal is worth stays known when the rest starts over
  def test_pedal_worth(self):
    car = SimpleBolt(20.)
    car.accel_per_pedal = 12.
    car.drive(0.5, 5.)

    car.controller.reset()
    car.CS.pedal_position = 0.
    car.drive(0., DT_PEDAL)

    pedal = car.pedals[-1]
    car.drive(1., DT_PEDAL)

    assert car.pedals[-1] < pedal + 0.15

  # The pedal counts for twice as much at a crawl as on the highway, and full regen on the way down gives the car no chance to see it
  def test_pedal_worth_slowing(self):
    car = SimpleBolt(30.)
    car.accel_per_pedal = 6.
    car.drive(0., 2.)
    car.drive(-3.5, 5.)

    car.CS.out.vEgo = 6.
    car.accel_per_pedal = 12.

    assert max(car.drive(0., 2.)) < 0.1

  # A first reading of the slope counts right away
  def test_pitch(self):
    car = SimpleBolt(20.)
    car.drive(0., 1.)

    pedal = car.pedals[-1]
    car.CC.orientationNED = [0., 0.05, 0.]
    car.drive(0., DT_PEDAL)

    assert car.pedals[-1] > pedal + 0.04

  # openpilot starts off gently, but a slope mustn't leave the car with less than it creeps with on flat road
  def test_pull_away(self):
    car = SimpleBolt(0., floor=0.8)
    car.CC.orientationNED = [0., 0.05, 0.]
    car.drive(0.2, 3.)

    self.assertAlmostEqual(car.CS.motor_accel, 0.8 + 0.4903, delta=0.02)

  # Turning openpilot on, or on again after the driver slowed the car, starts from where the pedal is. One real Bolt's line gives 127 at 120.6 sent
  def test_reset(self):
    for message, signals in (("EBCMRegenPaddle", {"RegenPaddle": 1}), ("ECMEngineStatus", {"BrakePressed": 1})):
      car = pedal_car()
      car.v_ego = 20.
      car.set_signals("AcceleratorPedal2", AcceleratorPedal2=127)
      car.run(100, accel=1., enabled=True, long_active=True)

      car.set_signals(message, **signals)
      car.run(4, enabled=True, long_active=True)
      car.set_signals(message, **dict.fromkeys(signals, 0))

      (first,) = sent_to(car.run(4, enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS)
      self.assertAlmostEqual(decode(first)["GAS_COMMAND"], 120.6, delta=2., msg=message)

  # openpilot's own acceleration overshoots as the wheels start to turn, which isn't a push from outside, so the car mustn't ease off
  def test_rolling_off(self):
    car = SimpleBolt(0., floor=0.8)
    car.drive(1., 1.)

    car.CS.out.standstill = False
    car.CS.out.vEgo = 0.3

    for _ in range(6):
      car.CS.out.aEgo = 2.
      car.drive(1., DT_PEDAL)

    assert car.CS.motor_accel > 0.95

  # The motor pushes before a stopped car moves, which isn't a wind that holds the car back. The wind from before the stop is gone too
  def test_standstill(self):
    car = SimpleBolt(20., floor=0.8)
    car.wind = 1.
    car.drive(0., 5.)

    car.CS.out.standstill = True
    car.CS.out.vEgo = 0.
    car.wind = 0.
    car.drive(-0.5, 3.)

    car.CS.out.standstill = False
    car.drive(1., 0.4)

    assert car.CS.motor_accel < 1.3

  # At a creep a stuck torque is wrong by as much in the wind as in what the motor gives, so the two cancel out
  def test_stuck_motor_signal(self):
    car = SimpleBolt(1.)
    car.drive(0., 1.)

    for _ in range(250):
      car.CS.motor_accel = 3.
      car.drive(0., DT_PEDAL)

    self.assertAlmostEqual(car.CS.out.aEgo, 0., delta=0.1)

  # A stuck torque over what openpilot asks for mustn't pass for a wind that holds the car back
  def test_stuck_motor_signal_slowing(self):
    car = SimpleBolt(20.)

    for _ in range(250):
      car.CS.motor_accel = 0.5
      car.drive(-0.5, DT_PEDAL)

    self.assertAlmostEqual(car.CS.out.aEgo, -0.5, delta=0.1)

  def test_stuck_request(self):
    car = SimpleBolt(20.)

    for _ in range(250):
      car.CS.motor_accel_request = -3.
      car.drive(0., DT_PEDAL)

    assert car.CS.out.aEgo < 1.55

  # The driver's brakes aren't a wind, so the car mustn't surge once they let go
  def test_takeover_brakes(self):
    car = SimpleBolt(20.)
    car.CS.out.brakePressed = True
    car.wind = 1.
    car.drive(0., 2.)

    car.CS.out.brakePressed = False
    car.wind = 0.

    assert max(car.drive(0., 2.)) < 0.25

  # The driver's foot has just come off, so the car is about to go to full regen, and its own acceleration still shows their last push
  def test_takeover_lifted_foot(self):
    car = SimpleBolt(20.)
    car.drive(0.5, 3.)

    for _ in range(2):
      car.controller.update_load(car.CC, car.CS)
      car.press(0.)

    car.controller.reset()

    assert min(car.drive(0., 2.)) > -0.2

  # The wind is known from the driver's own driving, so the car holds its speed from the first command on
  def test_takeover_wind(self):
    car = pedal_car()
    car.v_ego = 20.
    car.set_signals("AcceleratorPedal2", AcceleratorPedal2=127)
    car.set_signals("DriverTorqueRequest", DriverTorqueRequest=0.5 / MOTOR_ACCEL_PER_COUNT)
    car.set_signals("EBCMWheelSpdRear", RLWheelSpd=72, RRWheelSpd=72)
    car.set_signals("MotorTorque", MotorTorque=0.5 / MOTOR_ACCEL_PER_COUNT)
    car.run(400)

    (first,) = sent_to(car.run(4, enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS)

    self.assertAlmostEqual(decode(first)["GAS_COMMAND"], 120.6, delta=2.)

  # Frames from real Bolts, the last one past what 11 bits hold
  @parameterized.expand([("2ee22a15bc02", 2.7306, -1.8167), ("302a2c82bc02", 3.9442, 0.481)])
  def test_torque_request(self, frame, motor_accel_request, motor_accel_floor):
    car = pedal_car()

    receive(car, DRIVER_TORQUE_REQUEST_ADDRESS, frame)

    self.assertAlmostEqual(car.CI.CS.motor_accel_floor, motor_accel_floor, places=4)
    self.assertAlmostEqual(car.CI.CS.motor_accel_request, motor_accel_request, places=4)

  def test_wind(self):
    car = SimpleBolt(20.)
    car.wind = 0.5
    car.drive(0.5, 5.)

    self.assertAlmostEqual(car.CS.out.aEgo, 0.5, delta=0.05)

  # With no regen left by its own reading, the car still brakes at most twice as hard as asked
  def test_wrong_floor(self):
    car = SimpleBolt(20.)
    car.drive(0., 1.)

    pedal = car.pedals[-1]
    car.CS.motor_accel_floor = 0.
    car.drive(-0.1, DT_PEDAL)

    assert car.pedals[-1] > pedal - 0.02

  # A pedal hardly down can't tell what it's worth, and a wrong reading mustn't throw it
  @parameterized.expand([(1 / 254, 0.3), (0.2, 0.)])
  def test_wrong_worth(self, pedal_position, request):
    car = SimpleBolt(20., floor=0.)
    car.CS.motor_accel_request = request
    car.CS.pedal_position = pedal_position

    for _ in range(100):
      pedal = car.controller.update(car.CC, car.CS)

    car.CC.actuators.accel = 1.

    assert 0.1 < car.controller.update(car.CC, car.CS) - pedal < 0.4
