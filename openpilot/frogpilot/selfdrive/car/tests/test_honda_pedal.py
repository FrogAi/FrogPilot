from opendbc.car import gen_empty_fingerprint
from opendbc.car.honda.interface import CarInterface
from opendbc.car.honda.values import CAR, MODIFIED_CARS, CruiseButtons, HondaFlags, HondaSafetyFlags
from openpilot.cereal import log
from openpilot.common.parameterized import parameterized
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.controlsd import Controls

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_COMMAND_ADDRESS, sent_to
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import PEDAL_SENSOR_ADDRESS

ACC_HUD_ADDRESS = 0x30c
BRAKE_COMMAND_ADDRESS = 0x1fa
LKAS_HUD_ADDRESS = 0x33d

NO_TORQUE_ALERT_1 = 2
TMP_FAULT = 6


def honda_params(candidate, is_release=False, pedal=False):
  fingerprint = gen_empty_fingerprint()

  if pedal:
    fingerprint[0][PEDAL_SENSOR_ADDRESS] = 6
    fingerprint[1][PEDAL_SENSOR_ADDRESS] = 6  # where a Bosch Honda's own messages are

  return CarInterface.get_params(candidate, fingerprint, [], False, is_release, False)


class HondaCar(SimulatedCar):
  def __init__(self, candidate, is_release=False, pedal=True):
    super().__init__(honda_params(candidate, is_release=is_release, pedal=pedal))

  def set_speed(self, speed_kph):
    super().set_speed(speed_kph)

    self.set_signals("ENGINE_DATA", XMISSION_SPEED=speed_kph)


class TestHondaPanda(OpenpilotTestCase):
  # One car for each CAN file these cars use
  @parameterized.expand([CAR.ACURA_ILX, CAR.ACURA_RDX, CAR.HONDA_CIVIC, CAR.HONDA_CRV, CAR.HONDA_ODYSSEY])
  def test_commands_allowed(self, candidate):
    car = HondaCar(candidate)
    car.set_speed(36.)

    if car.CP.flags & HondaFlags.NIDEC_ALT_SCM_MESSAGES:
      car.set_signals("SCM_BUTTONS", MAIN_ON=1)
    else:
      car.set_signals("SCM_FEEDBACK", MAIN_ON=1)

    car.set_safety()

    for button in (CruiseButtons.DECEL_SET, 0):
      car.set_signals("SCM_BUTTONS", CRUISE_BUTTONS=button)

      car.read()
      car.receive()

    assert car.safety.get_controls_allowed()

    for accel, sends_gas in ((-3., False), (1., True)):
      sent = []
      for _ in range(100):
        car.read()
        car.receive()

        commands = car.control(accel=accel, torque=1.)

        assert not car.blocked(commands), accel

        sent += commands

      assert any(car.decode(message)["ENABLE"] for message in sent_to(sent, PEDAL_COMMAND_ADDRESS)) == sends_gas, accel

  def test_gas_pressed(self):
    car = HondaCar(CAR.HONDA_CIVIC)
    car.set_signals("POWERTRAIN_DATA", PEDAL_GAS=1)

    car.set_safety()

    for gas2, pressed in ((493, False), (494, True)):
      car.set_signals("GAS_SENSOR", INTERCEPTOR_GAS=492, INTERCEPTOR_GAS2=gas2)

      assert car.read().gasPressed == pressed, gas2

      car.receive()

      assert car.safety.get_gas_pressed_prev() == pressed, gas2


class TestHondaPedalCars(OpenpilotTestCase):
  def test_car_params(self):
    expected = honda_params(CAR.HONDA_ODYSSEY)
    expected.autoResumeSng = True
    expected.carFingerprint = CAR.HONDA_ODYSSEY_MODIFIED
    expected.flags |= HondaFlags.HAS_PEDAL.value
    expected.minEnableSpeed = -1.
    expected.pcmCruise = False
    expected.safetyConfigs[0].safetyParam |= HondaSafetyFlags.GAS_INTERCEPTOR.value

    for platform in (CAR.HONDA_ODYSSEY, CAR.HONDA_ODYSSEY_MODIFIED):
      assert honda_params(platform, pedal=True).to_dict() == expected.to_dict(), platform

  def test_cars(self):
    assert set(MODIFIED_CARS) == {car for car in CAR if not car.endswith("_MODIFIED")}

    for candidate, modified in MODIFIED_CARS.items():
      assert modified.config == candidate.config.override(car_docs=[], platform_str=modified), modified

  def test_pedal_used(self):
    for candidate in MODIFIED_CARS:
      CP = honda_params(candidate, pedal=True)

      if candidate.config.flags & HondaFlags.NIDEC and candidate not in (CAR.ACURA_RLX, CAR.HONDA_CLARITY, CAR.HONDA_ODYSSEY_TWN):
        assert CP.flags & HondaFlags.HAS_PEDAL, candidate
      else:
        assert CP.to_dict() == honda_params(candidate).to_dict(), candidate

  @parameterized.expand(sorted(MODIFIED_CARS.items()))
  def test_same_car(self, candidate, modified):
    outputs = []
    for platform in (candidate, modified):
      car = HondaCar(platform, pedal=False)

      # The Civic, the Clarity, and the CR-V count a mile as 1.6 km
      car.set_signals("CAR_SPEED", IMPERIAL_UNIT=1, ROUGH_CAR_SPEED_2=60)
      car.set_signals("CRUISE", CRUISE_SPEED_PCM=102)

      # Some cars read these in place of the usual ones
      car.set_signals("EPB_STATUS", EPB_STATE=1)
      car.set_signals("STANDSTILL", WHEELS_MOVING=1)

      # Past the STEER_THRESHOLD of the cars that have their own
      car.set_signals("STEER_STATUS", STEER_TORQUE_SENSOR=500)

      outputs.append([car.read().to_dict(), car.run(20, torque=1.)])

    stock_output, modified_output = outputs

    assert modified_output == stock_output


class TestHondaPedalFault(OpenpilotTestCase):
  def accel(self, controls, frames, a_target, faulted):
    fields = {
      "frogpilotCarState": {"pedalFaulted": faulted},
      "longitudinalPlan": {"aTarget": a_target},
      "selfdriveState": {"enabled": True},
    }
    controls.sm.update_msgs(0., [log.Event.new_message(**{service: values}).as_reader() for service, values in fields.items()])

    for _ in range(frames):
      CC, _ = controls.state_control()

    return CC.actuators.accel

  def test_gas_request(self):
    Params().put("CarParams", honda_params(CAR.HONDA_CIVIC, pedal=True).to_bytes(), block=True)

    controls = Controls()

    assert self.accel(controls, 100, 1., True) == 0.
    assert self.accel(controls, 1, 1., False) == self.accel(Controls(), 1, 1., False)

    assert self.accel(Controls(), 100, -1., True) == self.accel(Controls(), 100, -1., False) < -1.

  def test_timeout(self):
    car = HondaCar(CAR.HONDA_CIVIC)

    assert car.read().canValid

    for _ in range(30):
      CS = car.read(silent_messages=("GAS_SENSOR",))

    assert not CS.canValid


class TestHondaPedalGas(OpenpilotTestCase):
  def test_acc_hud(self):
    car = HondaCar(CAR.HONDA_ODYSSEY)

    (command,) = sent_to(car.run(1, accel=1.), ACC_HUD_ADDRESS)

    acc_hud = car.decode(command)

    assert (acc_hud["PCM_GAS"], acc_hud["PCM_SPEED"]) == (0, 0)

  # A stock Honda's limit falls as it nears the set speed
  def test_accel_limits(self):
    limits = CarInterface.get_pid_accel_limits(honda_params(CAR.HONDA_CIVIC, pedal=True), 20., 20.)

    assert limits == CarInterface.get_pid_accel_limits(honda_params(CAR.HONDA_CIVIC), 10., 20.)

  def test_brake(self):
    commands = []
    for pedal in (False, True):
      car = HondaCar(CAR.HONDA_CIVIC, pedal=pedal)
      car.set_signals("GAS_SENSOR", STATE=1)
      car.set_speed(72.)

      sent = car.run(20, accel=-3.)
      commands.append(sent_to(sent, BRAKE_COMMAND_ADDRESS))

      assert bool(sent_to(sent, PEDAL_COMMAND_ADDRESS)) == pedal, pedal

    assert commands[0] == commands[1]

  # Worked out by hand from comma's law
  @parameterized.expand([
    (CAR.ACURA_ILX, 0.96, 0., 0.0203),
    (CAR.ACURA_ILX, 0.96, 18., 0.1474656),
    (CAR.ACURA_ILX, -0.24, 72., 0.0115826),
    (CAR.HONDA_CIVIC, 0.96, 0., 0.0203),
    (CAR.HONDA_CIVIC, 0.96, 27., 0.1753211),
    (CAR.HONDA_CIVIC, -0.24, 72., 0.0115826),
  ])
  def test_law(self, candidate, accel, speed_kph, gas):
    car = HondaCar(candidate)
    car.set_speed(speed_kph)

    (command,) = sent_to(car.run(1, accel=accel), PEDAL_COMMAND_ADDRESS)

    self.assertAlmostEqual(car.actuators_output.gas, gas, places=6)
    self.assertAlmostEqual(car.decode(command)["GAS_COMMAND"] / 255., gas, delta=0.0005)

  @parameterized.expand([
    ("BRAKE_COMMAND", {"AEB_REQ_1": 1, "COMPUTER_BRAKE": 100}, True),
    ("GAS_SENSOR", {"STATE": 0}, False),
    ("GAS_SENSOR", {"STATE": 5}, True),
  ])
  def test_no_gas(self, message, signals, long_active):
    car = HondaCar(CAR.HONDA_CIVIC)
    car.set_signals(message, **signals)
    car.set_speed(72.)

    (command,) = sent_to(car.run(1, accel=1., long_active=long_active), PEDAL_COMMAND_ADDRESS)

    assert not any(command[2][:4])
    assert car.actuators_output.gas == 0.

  def test_rate_and_counter(self):
    car = HondaCar(CAR.HONDA_CIVIC)

    messages = sent_to(car.run(40), PEDAL_COMMAND_ADDRESS)

    assert [message[0] for message in messages] == list(range(0, 40, 2))
    assert [car.decode(message)["COUNTER_PEDAL"] for message in messages] == [index % 16 for index in range(20)]


class TestHondaPedalLowSpeed(OpenpilotTestCase):
  @parameterized.expand([
    (CAR.ACURA_ILX, 0.1094, False),
    (CAR.HONDA_PILOT, 0.0938, False),
    (CAR.HONDA_PILOT, 0.1094, True),
  ])
  def test_brake_pressed(self, candidate, user_brake, pressed):
    car = HondaCar(candidate)
    car.set_signals("VSA_STATUS", USER_BRAKE=user_brake)

    assert car.read().brakePressed == pressed

    car.set_signals("POWERTRAIN_DATA", BRAKE_PRESSED=1)

    assert car.read().brakePressed

  def test_lane_lines(self):
    car = HondaCar(CAR.ACURA_RDX)
    car.set_signals("STEER_STATUS", STEER_STATUS=TMP_FAULT)

    (command,) = sent_to(car.run(1), LKAS_HUD_ADDRESS)

    assert not car.decode(command)["SOLID_LANES"]

  # comma's alert ends 0.5 m/s above the lowest steering speed
  @parameterized.expand([
    (CAR.ACURA_ILX, 37.2, 37.21),
    (CAR.ACURA_RDX, 38.81, 38.82),
    (CAR.HONDA_PILOT, 21.11, 21.12),
  ])
  def test_low_speed_alert(self, candidate, low_kph, high_kph):
    for speed_kph, alert in ((low_kph, True), (high_kph, False)):
      car = HondaCar(candidate)
      car.set_speed(speed_kph)

      assert car.read().lowSpeedAlert == alert, speed_kph

  @parameterized.expand([
    (CAR.ACURA_ILX, 36., TMP_FAULT, True),
    (CAR.ACURA_RDX, 38.81, NO_TORQUE_ALERT_1, True),
    (CAR.ACURA_RDX, 38.81, TMP_FAULT, False),
    (CAR.ACURA_RDX, 38.82, TMP_FAULT, True),
  ])
  def test_steer_status(self, candidate, speed_kph, status, fault):
    car = HondaCar(candidate)
    car.set_signals("STEER_STATUS", STEER_STATUS=status)
    car.set_speed(speed_kph)

    assert car.read().steerFaultTemporary == fault
