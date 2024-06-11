import pytest

import cereal.messaging as messaging

from parameterized import parameterized

from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.honda.carstate import get_can_messages
from openpilot.selfdrive.car.honda.hondacan import CanBus
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR, HONDA_NIDEC_ALT_SCM_MESSAGES, MODIFIED_CARS, CruiseButtons, HondaFlags
from openpilot.selfdrive.controls.controlsd import Controls
from panda import Panda

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_COMMAND_ADDRESS, PEDAL_SENSOR_ADDRESS, sent_to

EventName = car.CarEvent.EventName

ACC_HUD_ADDRESS = 0x30c
BRAKE_COMMAND_ADDRESS = 0x1fa
LKAS_HUD_ADDRESS = 0x33d

NO_TORQUE_ALERT_1 = 2
TMP_FAULT = 6


def honda_params(candidate, is_release=False, pedal=False):
  Params().put_bool("IsReleaseBranch", is_release)

  fingerprint = gen_empty_fingerprint()

  if pedal:
    fingerprint[0][PEDAL_SENSOR_ADDRESS] = 6
    fingerprint[1][PEDAL_SENSOR_ADDRESS] = 6  # where a Bosch Honda's own messages are

  return CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=False)


class HondaCar(SimulatedCar):
  def __init__(self, candidate, is_release=False, pedal=True):
    CP = honda_params(candidate, is_release=is_release, pedal=pedal)
    super().__init__(CP, CanBus(CP).pt)

  def set_speed(self, speed_kph):
    super().set_speed(speed_kph)

    self.set_signals("ENGINE_DATA", XMISSION_SPEED=speed_kph)


class TestHondaPanda:
  # One car for each CAN file these cars use
  @parameterized.expand([CAR.ACURA_ILX, CAR.ACURA_RDX, CAR.HONDA_CIVIC, CAR.HONDA_CRV, CAR.HONDA_CRV_EU, CAR.HONDA_FIT, CAR.HONDA_ODYSSEY,
                         CAR.HONDA_ODYSSEY_CHN])
  def test_commands_allowed(self, candidate):
    honda_car = HondaCar(candidate)
    honda_car.set_speed(36.)

    if honda_car.CP.carFingerprint in HONDA_NIDEC_ALT_SCM_MESSAGES:
      honda_car.set_signals("SCM_BUTTONS", MAIN_ON=1)
    else:
      honda_car.set_signals("SCM_FEEDBACK", MAIN_ON=1)

    honda_car.set_safety()

    for button in (CruiseButtons.DECEL_SET, 0):
      honda_car.set_signals("SCM_BUTTONS", CRUISE_BUTTONS=button)

      honda_car.read()
      honda_car.receive()

    assert honda_car.safety.get_controls_allowed()

    for accel, sends_gas in ((-3., False), (1., True)):
      sent = []
      for _ in range(100):
        honda_car.read()
        honda_car.receive()

        commands = honda_car.control(accel=accel, steer=1.)

        assert not honda_car.blocked(commands), accel

        sent += commands

      assert any(honda_car.decode(message)["ENABLE"] for message in sent_to(sent, PEDAL_COMMAND_ADDRESS)) == sends_gas, accel

  def test_gas_pressed(self):
    honda_car = HondaCar(CAR.HONDA_CIVIC)
    honda_car.set_signals("POWERTRAIN_DATA", PEDAL_GAS=1)

    honda_car.set_safety()

    for gas2, pressed in ((493, False), (494, True)):
      honda_car.set_signals("GAS_SENSOR", INTERCEPTOR_GAS=492, INTERCEPTOR_GAS2=gas2)

      assert honda_car.read().gasPressed == pressed, gas2

      honda_car.receive()

      assert honda_car.safety.get_gas_pressed_prev() == pressed, gas2


class TestHondaPedalCars:
  def test_car_params(self):
    expected = honda_params(CAR.HONDA_ODYSSEY)
    expected.autoResumeSng = True
    expected.carFingerprint = CAR.HONDA_ODYSSEY_MODIFIED
    expected.flags |= HondaFlags.HAS_PEDAL.value
    expected.minEnableSpeed = -1.
    expected.pcmCruise = False
    expected.safetyConfigs[0].safetyParam |= Panda.FLAG_HONDA_GAS_INTERCEPTOR

    for platform in (CAR.HONDA_ODYSSEY, CAR.HONDA_ODYSSEY_MODIFIED):
      assert honda_params(platform, pedal=True).to_dict() == expected.to_dict(), platform

  def test_cars(self):
    assert set(MODIFIED_CARS) == {candidate for candidate in CAR if not candidate.endswith("_MODIFIED")}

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
      honda_car = HondaCar(platform, pedal=False)

      # The Civic, the Clarity, and the CR-V count a mile as 1.6 km
      honda_car.set_signals("CAR_SPEED", IMPERIAL_UNIT=1, ROUGH_CAR_SPEED_2=60)
      honda_car.set_signals("CRUISE", CRUISE_SPEED_PCM=102)

      # Some cars read these in place of the usual ones
      honda_car.set_signals("EPB_STATUS", EPB_STATE=1)
      honda_car.set_signals("STANDSTILL", WHEELS_MOVING=1)

      # Past the STEER_THRESHOLD of the cars that have their own
      honda_car.set_signals("STEER_STATUS", STEER_TORQUE_SENSOR=500)

      outputs.append([honda_car.read().to_dict(), honda_car.run(20, steer=1.), get_can_messages(honda_car.CP, "GEARBOX")])

    stock_output, modified_output = outputs

    assert modified_output == stock_output


class TestHondaPedalFault:
  def accel(self, frames, a_target, faulted, controls=None):
    if controls is None:
      controls = Controls(CI=HondaCar(CAR.HONDA_CIVIC).CI)

    controls.enabled = True

    frogpilot_car_state = messaging.new_message("frogpilotCarState")
    frogpilot_car_state.frogpilotCarState.pedalFaulted = faulted

    longitudinal_plan = messaging.new_message("longitudinalPlan")
    longitudinal_plan.longitudinalPlan.aTarget = a_target

    controls.sm.update_msgs(0., [frogpilot_car_state.as_reader(), longitudinal_plan.as_reader()])

    for _ in range(frames):
      CC, _ = controls.state_control(car.CarState(vEgo=10.).as_reader())

    return CC.actuators.accel

  def test_gas_request(self):
    controls = Controls(CI=HondaCar(CAR.HONDA_CIVIC).CI)

    assert self.accel(100, 1., True, controls) == 0.
    assert self.accel(1, 1., False, controls) == self.accel(1, 1., False)

    assert self.accel(100, -1., True) == self.accel(100, -1., False) < -1.

  def test_timeout(self):
    honda_car = HondaCar(CAR.HONDA_CIVIC)

    assert honda_car.read().canValid

    for _ in range(30):
      CS = honda_car.read(silent_messages=("GAS_SENSOR",))

    assert not CS.canValid


class TestHondaPedalGas:
  def test_acc_hud(self):
    honda_car = HondaCar(CAR.HONDA_ODYSSEY)

    (command,) = sent_to(honda_car.run(1, accel=1.), ACC_HUD_ADDRESS)

    acc_hud = honda_car.decode(command)

    assert (acc_hud["PCM_GAS"], acc_hud["PCM_SPEED"]) == (0, 0)

  # A stock Honda's limit falls as it nears the set speed
  def test_accel_limits(self):
    limits = CarInterface.get_pid_accel_limits(honda_params(CAR.HONDA_CIVIC, pedal=True), 20., 20.)

    assert limits == CarInterface.get_pid_accel_limits(honda_params(CAR.HONDA_CIVIC), 10., 20.)

  def test_brake(self):
    commands = []
    for pedal in (False, True):
      honda_car = HondaCar(CAR.HONDA_CIVIC, pedal=pedal)
      honda_car.set_signals("GAS_SENSOR", STATE=1)
      honda_car.set_speed(72.)

      sent = honda_car.run(20, accel=-3.)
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
    honda_car = HondaCar(candidate)
    honda_car.set_speed(speed_kph)

    (command,) = sent_to(honda_car.run(1, accel=accel), PEDAL_COMMAND_ADDRESS)

    assert honda_car.actuators_output.gas == pytest.approx(gas, abs=5e-7)
    assert honda_car.decode(command)["GAS_COMMAND"] / 255. == pytest.approx(gas, abs=0.0005)

  @parameterized.expand([
    ("BRAKE_COMMAND", {"AEB_REQ_1": 1, "COMPUTER_BRAKE": 100}, True),
    ("GAS_SENSOR", {"STATE": 0}, False),
    ("GAS_SENSOR", {"STATE": 5}, True),
  ])
  def test_no_gas(self, message, signals, long_active):
    honda_car = HondaCar(CAR.HONDA_CIVIC)
    honda_car.set_signals(message, **signals)
    honda_car.set_speed(72.)

    (command,) = sent_to(honda_car.run(1, accel=1., long_active=long_active), PEDAL_COMMAND_ADDRESS)

    assert not any(command[2][:4])
    assert honda_car.actuators_output.gas == 0.

  def test_rate_and_counter(self):
    honda_car = HondaCar(CAR.HONDA_CIVIC)

    messages = sent_to(honda_car.run(40), PEDAL_COMMAND_ADDRESS)

    assert [message[0] for message in messages] == list(range(0, 40, 2))
    assert [honda_car.decode(message)["COUNTER_PEDAL"] for message in messages] == [index % 16 for index in range(20)]


class TestHondaPedalLowSpeed:
  @parameterized.expand([
    (CAR.ACURA_ILX, 0.1094, False),
    (CAR.HONDA_PILOT, 0.0938, False),
    (CAR.HONDA_PILOT, 0.1094, True),
  ])
  def test_brake_pressed(self, candidate, user_brake, pressed):
    honda_car = HondaCar(candidate)
    honda_car.set_signals("VSA_STATUS", USER_BRAKE=user_brake)

    assert honda_car.read().brakePressed == pressed

    honda_car.set_signals("POWERTRAIN_DATA", BRAKE_PRESSED=1)

    assert honda_car.read().brakePressed

  def test_lane_lines(self):
    honda_car = HondaCar(CAR.ACURA_RDX)
    honda_car.set_signals("STEER_STATUS", STEER_STATUS=TMP_FAULT)

    (command,) = sent_to(honda_car.run(1), LKAS_HUD_ADDRESS)

    assert not honda_car.decode(command)["SOLID_LANES"]

  # comma's alert starts 0.5 m/s above the lowest steering speed
  @parameterized.expand([
    (CAR.ACURA_ILX, 37.2, 37.21),
    (CAR.ACURA_RDX, 38.81, 38.82),
    (CAR.HONDA_PILOT, 21.11, 21.12),
  ])
  def test_low_speed_alert(self, candidate, low_kph, high_kph):
    for speed_kph, alert in ((low_kph, True), (high_kph, False)):
      honda_car = HondaCar(candidate)

      for speed in (72., speed_kph):
        honda_car.set_speed(speed)
        CS = honda_car.read()

      assert (EventName.belowSteerSpeed in [event.name for event in CS.events]) == alert, speed_kph

  @parameterized.expand([
    (CAR.ACURA_ILX, 36., TMP_FAULT, True),
    (CAR.ACURA_RDX, 38.81, NO_TORQUE_ALERT_1, True),
    (CAR.ACURA_RDX, 38.81, TMP_FAULT, False),
    (CAR.ACURA_RDX, 38.82, TMP_FAULT, True),
  ])
  def test_steer_status(self, candidate, speed_kph, status, fault):
    honda_car = HondaCar(candidate)
    honda_car.set_signals("STEER_STATUS", STEER_STATUS=status)
    honda_car.set_speed(speed_kph)

    assert honda_car.read().steerFaultTemporary == fault
