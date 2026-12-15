import math

from opendbc.car import ACCELERATION_DUE_TO_GRAVITY, gen_empty_fingerprint, structs
from opendbc.car.gm.fingerprints import FALLBACK_FINGERPRINTS, FINGERPRINTS
from opendbc.car.gm.interface import CarInterface
from opendbc.car.gm.tests.test_gm import read_car_state, recognize
from opendbc.car.gm.values import CAR, AccState, CanBus
from openpilot.cereal import log
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.car_events import CarEvents
from openpilot.selfdrive.controls.lib.longcontrol import LongControl

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import FRICTION_BRAKE_ADDRESS, STEERING_ADDRESS, fingerprinted_car, sent_to
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import PEDAL_SENSOR_ADDRESS, gm_params

EventName = log.OnroadEvent.EventName

ACC_DASHBOARD_ADDRESS = 0x370
GAS_REGEN_ADDRESS = 0x2CB
SMART_ASCM_ADDRESS = 0x2FF

# What comma's own test car sends while its camera is silent
TRAILBLAZER_MESSAGES = {
  190: 6, 193: 8, 197: 8, 201: 8, 209: 7, 211: 2, 241: 6, 249: 8, 288: 5, 289: 8, 298: 8, 304: 3, 309: 8, 311: 8, 313: 8, 320: 4, 328: 1, 352: 5, 381: 8,
  386: 8, 388: 8, 413: 8, 451: 8, 452: 8, 453: 6, 455: 7, 479: 3, 481: 7, 485: 8, 489: 8, 497: 8, 500: 6, 501: 8, 532: 6, 560: 8, 562: 8, 563: 5, 565: 5,
  707: 8, 761: 7, 810: 8, 840: 5, 842: 5, 844: 8, 977: 8, 1001: 8, 1011: 6, 1017: 8, 1020: 8, 1217: 8, 1221: 5, 1233: 8, 1249: 8, 1259: 8, 1261: 7, 1263: 4,
  1265: 8, 1267: 1, 1271: 8, 1280: 4, 1300: 8
}

VOLT_2017_MESSAGES = {0x121: 8}


def read_commands(candidate, accel, is_release=False, **controls):
  car = SimulatedCar(gm_params(candidate, alpha_long=True, is_release=is_release))

  sent = car.control(accel=accel, **controls)

  (brake_message,) = sent_to(sent, FRICTION_BRAKE_ADDRESS)
  (gas_message,) = sent_to(sent, GAS_REGEN_ADDRESS)

  return car.decode(gas_message)["GasRegenCmd"], car.decode(brake_message)["FrictionBrakeCmd"]


def stopped_volt(is_release=False, messages=VOLT_2017_MESSAGES):
  car = VoltCar(messages, is_release)
  car.drive(200, should_stop=True)

  return car


class VoltCar(SimulatedCar):
  def __init__(self, messages, is_release):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.POWERTRAIN] = messages

    super().__init__(CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], False, is_release, False))

    self.CC = structs.CarControl()

    self.car_events = CarEvents(self.CP)

    self.long_control = LongControl(self.CP)

  # Each frame's CarControl is made as controlsd makes it, and used in the next one
  def drive(self, frames, cruise_state=AccState.STANDSTILL, enabled=True, should_stop=False, speed=0.):
    self.set_signals("AcceleratorPedal2", CruiseState=cruise_state)
    self.set_signals("EBCMWheelSpdRear", RLWheelSpd=speed, RRWheelSpd=speed)

    sent = []
    for _ in range(frames):
      CS = self.read()

      self.events = self.car_events.update(CS, CS, self.CC)

      sent += [(None, *message) for message in self.CI.apply(self.CC.as_reader(), self.nanos)[1]]

      self.CC = structs.CarControl(enabled=enabled, longActive=enabled)
      self.CC.cruiseControl.resume = enabled and CS.cruiseState.standstill and not should_stop

      self.CC.actuators.longControlState = self.long_control.long_control_state
      self.CC.actuators.accel = float(self.long_control.update(enabled, CS, 1., should_stop, CarInterface.get_pid_accel_limits(self.CP, 0., 0.)))

    return sent

  def read_sent(self, sent, address, signal):
    return [self.decode(message)[signal] for message in sent_to(sent, address)]


class TestGMACCCars(OpenpilotTestCase):
  @parameterized.expand([(CAR.BUICK_BABYENCLAVE, CAR.CHEVROLET_TRAVERSE), (CAR.CHEVROLET_TRAX, CAR.CHEVROLET_TRAILBLAZER)])
  def test_setup(self, candidate, similar_car):
    CP = gm_params(candidate)
    similar_CP = gm_params(similar_car)

    for name in ("alphaLongitudinalAvailable", "minEnableSpeed", "steerActuatorDelay"):
      assert getattr(CP, name) == getattr(similar_CP, name), name

  def test_torque_tune(self):
    for candidate in (CAR.BUICK_REGAL, CAR.CADILLAC_ATS, CAR.CHEVROLET_MALIBU, CAR.HOLDEN_ASTRA):
      assert gm_params(candidate).lateralTuning.which() == "torque", candidate

  def test_trailblazer(self):
    # Stock can't tell it from an Equinox or a Silverado, and all of its messages are on the Baby Enclave's list too
    assert recognize(None, TRAILBLAZER_MESSAGES, {}) is None

  def test_volt_camera_harness(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.CAMERA][0x180] = 4

    assert CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], False, False, False).dashcamOnly


class TestGMHills(OpenpilotTestCase):
  # On a level road, the Bolt brakes under 0 m/s^2 and the Volt under -1 m/s^2
  @parameterized.expand([
    (CAR.CHEVROLET_BOLT_EUV, 0.9, -1., -0.1),
    (CAR.CHEVROLET_VOLT, -2.1, 1., -2.1),
    (CAR.CHEVROLET_VOLT, -1.9, 1., -0.9),
  ])
  def test_slope(self, candidate, accel, slope, brake_accel):
    gas, brake = read_commands(candidate, accel, pitch=math.asin(slope / ACCELERATION_DUE_TO_GRAVITY))

    _, level_brake = read_commands(candidate, brake_accel)
    level_gas, _ = read_commands(candidate, accel + slope)

    assert brake == level_brake
    assert gas == level_gas

  def test_stopping(self):
    _, brake = read_commands(CAR.CHEVROLET_VOLT, -1.9, pitch=-0.1)
    _, stopping_brake = read_commands(CAR.CHEVROLET_VOLT, -1.9, long_control_state="stopping", pitch=-0.1)

    assert stopping_brake == brake

  @parameterized.expand([({"is_release": True},), ({"long_control_state": "stopping"},)])
  def test_unchanged(self, conditions):
    commands = read_commands(CAR.CHEVROLET_VOLT, -1.9, pitch=0.1, **conditions)

    assert commands == read_commands(CAR.CHEVROLET_VOLT, -1.9, **conditions)


class TestGMSmartASCM(OpenpilotTestCase):
  @parameterized.expand([CAR.CADILLAC_XT4, CAR.CHEVROLET_VOLT])
  def test_recognized(self, candidate):
    assert fingerprinted_car({**FINGERPRINTS[candidate][0], SMART_ASCM_ADDRESS: 4}) == candidate

  def test_xt4(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.POWERTRAIN][SMART_ASCM_ADDRESS] = 4

    assert CarInterface.get_params(CAR.CADILLAC_XT4, fingerprint, [], False, False, False).to_dict() == gm_params(CAR.CADILLAC_XT4_MODIFIED).to_dict()
    assert read_car_state(CAR.CADILLAC_XT4_MODIFIED, FINGERPRINTS[CAR.CADILLAC_XT4][0], {STEERING_ADDRESS: 4, ACC_DASHBOARD_ADDRESS: 6}).canValid


class TestGMVoltCC(OpenpilotTestCase):
  def test_acc_volt(self):
    # Every Volt on comma's list sends 0x771
    assert fingerprinted_car({**FALLBACK_FINGERPRINTS[CAR.CHEVROLET_VOLT_CC][0], 0x771: 7}) != CAR.CHEVROLET_VOLT_CC

  def test_steers_like_volt(self):
    volt = CarInterface(gm_params(CAR.CHEVROLET_VOLT_MODIFIED))
    volt_cc = CarInterface(gm_params(CAR.CHEVROLET_VOLT_CC))

    assert volt_cc.CP.lateralTuning.to_dict() == volt.CP.lateralTuning.to_dict()
    assert volt_cc.CP.minSteerSpeed == volt.CP.minSteerSpeed
    assert volt_cc.get_steer_feedforward_function() == volt.get_steer_feedforward_function()


class TestGMVoltSNG(OpenpilotTestCase):
  @parameterized.expand([
    ({}, True),
    ({"cruise_state": AccState.ACTIVE}, False),
    ({"cruise_state": AccState.OFF}, True),
    ({"cruise_state": AccState.OFF, "should_stop": True}, False),
    ({"cruise_state": AccState.OFF, "speed": 1.}, False),
  ])
  def test_alert(self, conditions, shown):
    car = stopped_volt()

    alerts = []
    for _ in range(105):
      car.drive(1, **conditions)

      alerts.append(EventName.resumeRequired in car.events.names)

    assert not any(alerts[:100])
    assert alerts[-1] == shown

  def test_brakes(self):
    car = stopped_volt()

    (stop_brake,) = car.read_sent(car.drive(4, should_stop=True), FRICTION_BRAKE_ADDRESS, "FrictionBrakeCmd")

    assert stop_brake < 0

    for index, (conditions, held) in enumerate((
      ({"cruise_state": AccState.OFF}, True),
      ({"cruise_state": AccState.OFF, "should_stop": True}, True),
      ({"cruise_state": AccState.ACTIVE, "should_stop": True}, True),
      ({"cruise_state": AccState.ACTIVE}, False),
      ({"cruise_state": AccState.STANDSTILL}, True),
      ({"cruise_state": AccState.OFF, "speed": 1.}, False),
      ({"cruise_state": AccState.OFF}, True))):
      sent = car.drive(8, **conditions)
      brakes = car.read_sent(sent, FRICTION_BRAKE_ADDRESS, "FrictionBrakeCmd")

      if held:
        assert set(brakes) == {stop_brake}, index
        assert set(car.read_sent(sent, GAS_REGEN_ADDRESS, "GasRegenCmd")) == {-650.}, index
      else:
        assert brakes[-1] == 0, index

  @parameterized.expand([
    (VOLT_2017_MESSAGES, False, True),
    (VOLT_2017_MESSAGES, True, False),
    ({**VOLT_2017_MESSAGES, PEDAL_SENSOR_ADDRESS: 8}, False, False),
    ({0x121: 1}, False, False),
  ])
  def test_cars(self, messages, is_release, leaves_stops):
    car = stopped_volt(is_release, messages)

    assert (0 in car.read_sent(car.drive(8), GAS_REGEN_ADDRESS, "GasRegenCmdActive")) == leaves_stops

    brakes = car.read_sent(car.drive(105, cruise_state=AccState.OFF), FRICTION_BRAKE_ADDRESS, "FrictionBrakeCmd")

    assert (brakes[-1] < 0) == leaves_stops
    assert (EventName.resumeRequired in car.events.names) == leaves_stops

  # The hold ends one frame before the next message, then on the same frame
  @parameterized.expand([(7,), (8,)])
  def test_left_hold(self, frames):
    car = stopped_volt()

    assert 0 in car.read_sent(car.drive(frames), GAS_REGEN_ADDRESS, "GasRegenCmdActive")

    sent = car.drive(4, cruise_state=AccState.OFF) + car.drive(40)

    assert 0 not in car.read_sent(sent, GAS_REGEN_ADDRESS, "GasRegenCmdActive")

  def test_stopping(self):
    car = VoltCar(VOLT_2017_MESSAGES, False)
    stock_car = VoltCar({}, False)

    brakes = car.read_sent(car.drive(200, should_stop=True), FRICTION_BRAKE_ADDRESS, "FrictionBrakeCmd")
    stock_brakes = stock_car.read_sent(stock_car.drive(200, should_stop=True), FRICTION_BRAKE_ADDRESS, "FrictionBrakeCmd")

    assert brakes == stock_brakes

  def test_tries(self):
    car = stopped_volt()

    for index, (frames, conditions, active) in enumerate((
      (40, {}, [1, 0, 0, 0, 0, 0, 1, 1, 1, 1]),
      (8, {"should_stop": True}, [1, 1]),
      (8, {}, [1, 0]),
      (8, {"enabled": False, "speed": 1.}, [1, 0]),
      (8, {"enabled": False}, [0, 0]),
      (32, {}, [0, 0, 0, 0, 0, 0, 1, 1]))):
      assert car.read_sent(car.drive(frames, **conditions), GAS_REGEN_ADDRESS, "GasRegenCmdActive") == active, index
