from unittest import mock

from opendbc.car import gen_empty_fingerprint
from opendbc.car.toyota import carcontroller
from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR, MODIFIED_CARS, ToyotaFlags, ToyotaSafetyFlags
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_COMMAND_ADDRESS, sent_to
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import PEDAL_SENSOR_ADDRESS

ACC_CONTROL_ADDRESS = 0x343
SMART_DSU_ADDRESS = 0x2FF


def toyota_params(candidate, openpilot_long=True, pedal=False):
  fingerprint = gen_empty_fingerprint()

  if openpilot_long:
    fingerprint[0][SMART_DSU_ADDRESS] = 4

  if pedal:
    fingerprint[0][PEDAL_SENSOR_ADDRESS] = 6

  return CarInterface.get_params(candidate, fingerprint, [], openpilot_long, False, False)


class ToyotaCar(SimulatedCar):
  def __init__(self, candidate):
    super().__init__(toyota_params(candidate, pedal=True))


class TestToyotaPanda(OpenpilotTestCase):
  def test_commands_allowed(self):
    car = ToyotaCar(CAR.TOYOTA_PRIUS)
    car.set_signals("PCM_CRUISE", CRUISE_ACTIVE=1)
    car.set_signals("STEER_TORQUE_SENSOR", STEER_TORQUE_EPS=1000)
    car.set_speed(18.)

    car.set_safety()

    for _ in range(100):
      car.read()
      car.receive()

      assert not car.blocked(car.control(accel=1., torque=1.))

    assert car.actuators_output.gas > 0.

  def test_gas_pressed(self):
    car = ToyotaCar(CAR.TOYOTA_CAMRY)
    car.set_signals("PCM_CRUISE", GAS_RELEASED=0)

    car.set_safety()

    for gas2, pressed in ((806, False), (807, True)):
      car.set_signals("GAS_SENSOR", INTERCEPTOR_GAS=805, INTERCEPTOR_GAS2=gas2)

      assert car.read().gasPressed == pressed, gas2

      car.receive()

      assert car.safety.get_gas_pressed_prev() == pressed, gas2


class TestToyotaPedalCars(OpenpilotTestCase):
  def test_car_params(self):
    expected = toyota_params(CAR.TOYOTA_COROLLA)
    expected.flags |= ToyotaFlags.HAS_PEDAL.value
    expected.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.GAS_INTERCEPTOR.value

    for platform in (CAR.TOYOTA_COROLLA, CAR.TOYOTA_COROLLA_MODIFIED):
      assert toyota_params(platform, pedal=True).to_dict() == expected.to_dict(), platform

  def test_cars(self):
    stock_cars = {car for car in CAR if not car.endswith("_MODIFIED")}
    older_cars = {car for car in stock_cars if not car.config.flags & ToyotaFlags.TSS2}
    radar_acc_cars = {car for car in stock_cars if car.config.flags & (ToyotaFlags.RADAR_ACC | ToyotaFlags.SECOC) == ToyotaFlags.RADAR_ACC}

    assert set(MODIFIED_CARS) == (older_cars - {CAR.LEXUS_LS}) | radar_acc_cars

    for candidate, modified in MODIFIED_CARS.items():
      assert modified.config == candidate.config.override(car_docs=[], platform_str=modified), modified

  # The Prius v is the car comma's code names, and it has a steering scale of its own
  def test_same_car(self):
    outputs = []
    for platform in (CAR.TOYOTA_PRIUS_V, CAR.TOYOTA_PRIUS_V_MODIFIED):
      car = SimulatedCar(toyota_params(platform, openpilot_long=False))
      car.set_signals("STEER_TORQUE_SENSOR", STEER_TORQUE_EPS=1000)

      output = [car.read().to_dict(), car.run(1)]
      output.append([sorted(parser.addresses) for parser in car.CI.can_parsers.values()])

      outputs.append(output)

    stock_output, modified_output = outputs

    assert modified_output == stock_output

  @parameterized.expand([(CAR.TOYOTA_CAMRY, False), (CAR.TOYOTA_CAMRY_TSS2, True), (CAR.TOYOTA_RAV4_TSS2_2022, True)])
  def test_unused_pedal(self, candidate, openpilot_long):
    assert toyota_params(candidate, openpilot_long, pedal=True).to_dict() == toyota_params(candidate, openpilot_long).to_dict()


class TestToyotaPedalFault(OpenpilotTestCase):
  # openpilot asks for no more gas during a fault, and what the car loses meanwhile mustn't come back at once
  def test_coasting(self):
    car = ToyotaCar(CAR.TOYOTA_CAMRY)
    car.set_signals("GAS_SENSOR", STATE=1)
    car.set_speed(36.)
    car.read()

    car.set_speed(33.)

    command = sent_to(car.run(30, long_control_state="pid"), ACC_CONTROL_ADDRESS)[-1]

    assert car.decode(command)["ACCEL_CMD"] == 0.

  def test_timeout(self):
    car = ToyotaCar(CAR.TOYOTA_CAMRY)

    assert car.read().canValid

    for _ in range(30):
      CS = car.read(silent_messages=("GAS_SENSOR",))

    assert not CS.canValid


class TestToyotaPedalGas(OpenpilotTestCase):
  def check_gas(self, candidate, speed_kph, accel, gas):
    car = ToyotaCar(candidate)
    car.set_speed(speed_kph)

    # Long enough for the acceleration sent to climb to the one asked for
    car.run(40, accel=accel)

    self.assertAlmostEqual(car.actuators_output.gas, gas, msg=(speed_kph, accel), places=5)

  # A pedal car's own cruise control is sent what a newer car's is
  def test_accel_command(self):
    commands = []
    for candidate in (CAR.TOYOTA_CAMRY, CAR.TOYOTA_CAMRY_TSS2):
      car = ToyotaCar(candidate)
      car.set_signals("ACC_CONTROL", ACC_TYPE=1)
      car.set_signals("PCM_CRUISE", GAS_RELEASED=1)
      car.set_speed(36.)

      commands.append(sent_to(car.run(40, accel=0.5, long_control_state="pid"), ACC_CONTROL_ADDRESS))

    assert commands[0] == commands[1]

  def test_last_sent_accel(self):
    car = ToyotaCar(CAR.TOYOTA_CAMRY)
    car.set_speed(18.)

    # It climbs by 0.12 m/s^2 every third frame
    (command,) = sent_to(car.run(1, accel=1.5), PEDAL_COMMAND_ADDRESS)

    self.assertAlmostEqual(car.decode(command)["GAS_COMMAND"] / 255., 0.0783, delta=0.0005)

  # Worked out by hand from comma's law
  @parameterized.expand([
    (CAR.LEXUS_ES, 18., 0.5, 0.104973),
    (CAR.TOYOTA_CAMRY, 18., 0.5, 0.252669),
    (CAR.TOYOTA_CAMRY, 30.58, 1.5, 0.5),
    (CAR.TOYOTA_CAMRY, 46.68, 1.5, 0.),
    (CAR.TOYOTA_COROLLA, 0., 0.39, 0.),
    (CAR.TOYOTA_COROLLA, 0., 0.41, 0.0273),
    (CAR.TOYOTA_COROLLA, 18., 0.5, 0.155027),
    (CAR.TOYOTA_HIGHLANDER, 18., 0.5, 0.131217),
    (CAR.TOYOTA_RAV4, 18., 0.5, 0.143101),
  ])
  def test_law(self, candidate, speed_kph, accel, gas):
    self.check_gas(candidate, speed_kph, accel, gas)

  @parameterized.expand([
    ({"long_active": False}, "GAS_SENSOR", {}),
    ({"long_control_state": "stopping"}, "GAS_SENSOR", {}),
    ({}, "ESP_CONTROL", {"BRAKE_HOLD_ACTIVE": 1}),
    ({}, "GAS_SENSOR", {"STATE": 5}),
    ({}, "PRE_COLLISION", {"FORCE": -1000, "PRECOLLISION_ACTIVE": 1}),
  ])
  def test_no_gas(self, controls, message, signals):
    car = ToyotaCar(CAR.TOYOTA_CAMRY)
    car.set_signals(message, **signals)
    car.set_speed(18.)

    (command,) = sent_to(car.run(1, accel=1., **controls), PEDAL_COMMAND_ADDRESS)

    assert not any(command[2][:4])
    assert car.actuators_output.gas == 0.

  def test_rate_and_counter(self):
    car = ToyotaCar(CAR.TOYOTA_CAMRY)

    messages = sent_to(car.run(40, long_active=False), PEDAL_COMMAND_ADDRESS)

    assert [message[0] for message in messages] == list(range(0, 40, 2))
    assert [car.decode(message)["COUNTER_PEDAL"] for message in messages] == [index % 16 for index in range(20)]

  @mock.patch.object(carcontroller, "STOP_AND_GO_CAR", {CAR.TOYOTA_PRIUS_MODIFIED})
  def test_stop_and_go(self):
    for speed_kph, accel, gas in ((0., 0., 0.), (0., 0.01, 0.12), (0.01, 1., 0.)):
      self.check_gas(CAR.TOYOTA_PRIUS, speed_kph, accel, gas)


class TestToyotaPedalStops(OpenpilotTestCase):
  def test_cruise_standstill(self):
    car = ToyotaCar(CAR.TOYOTA_CAMRY)
    car.set_signals("PCM_CRUISE", CRUISE_STATE=7)

    assert not car.read().cruiseState.standstill

  @parameterized.expand([0, ToyotaFlags.HYBRID.value])
  def test_hold(self, hybrid_flag):
    car = ToyotaCar(CAR.TOYOTA_CAMRY)
    car.CP.flags |= hybrid_flag

    # The car's cruise control is running in 8 and holding the car in 7
    for speed_kph, cruise_state, asks_to_hold in ((0., 8, True), (0., 7, False), (0., 8, False), (36., 8, False), (0., 8, True)):
      car.set_signals("PCM_CRUISE", CRUISE_STATE=cruise_state)
      car.set_speed(speed_kph)

      command = car.decode(sent_to(car.run(6, accel=1.), ACC_CONTROL_ADDRESS)[-1])

      assert command["RELEASE_STANDSTILL"] != asks_to_hold, (speed_kph, cruise_state)
