import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.byd.carcontroller import CarController
from openpilot.selfdrive.car.byd.carstate import CarState
from openpilot.selfdrive.car.byd.interface import CarInterface
from openpilot.selfdrive.car.byd.values import CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda.tests.libpanda import libpanda_py


def decode(sends, message):
  parser = CANParser(DBC[CAR.BYD_ATTO_3]["pt"], [(message, 0)], 0)
  parser.update_strings([can_list_to_can_capnp(sends)])

  return parser.vl_all[message]


def get_params():
  return CarInterface.get_params(CAR.BYD_ATTO_3, gen_empty_fingerprint(), [], experimental_long=False, docs=False)


class TestByd:
  def setup_method(self):
    self.CI = CarInterface(get_params(), CarController, CarState)
    self.packer = CANPacker(DBC[CAR.BYD_ATTO_3]["pt"])

  def _update(self, **msgs):
    can = [self.packer.make_can_msg(name, 0, values) for name, values in msgs.items()]
    return self.CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

  def _steer(self, lat_active=True, **eps):
    """Runs one steering command. Returns the car's state and whether the EPS was asked to steer"""
    CC = car.CarControl.new_message(enabled=True, latActive=lat_active).as_reader()
    steering = []
    for _ in range(2):
      CS = self._update(STEERING_TORQUE=eps)
      steering += decode(self.CI.apply(CC, 0)[1], "STEERING_MODULE_ADAS")["STEER_REQ"]
    return CS, steering == [1]

  def test_can_valid_without_cluster_speed(self):
    for _ in range(10):
      can = []
      for parser, bus in ((self.CI.cp, 0), (self.CI.cp_cam, 2)):
        can += [self.packer.make_can_msg(name, bus, {}) for name in parser.vl if isinstance(name, str) and name != "METER_SPEED"]
      CS = self.CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.canValid

  def test_cancel(self):
    CC = car.CarControl.new_message(cruiseControl={"cancel": True}).as_reader()
    pressed = []
    for frame in range(160):
      # the car sends its buttons 20 times a second
      counter = (frame // 5 + 4) % 16
      if frame % 5 == 0:
        self._update(PCM_BUTTONS={"COUNTER": counter})
      sent = decode(self.CI.apply(CC, 0)[1], "PCM_BUTTONS")
      if sent["COUNTER"]:
        assert (sent["ACC_ON_BTN"], sent["COUNTER"]) == ([1], [(counter + 1) % 16])
        pressed.append(frame)

    # once for each of the car's own messages, then let go before the next press
    assert pressed == [20, 25, 60, 65, 100, 105, 140, 145]

  def test_car_state(self):
    # with ACC on, the throttle is open without the driver's foot
    CS = self._update(DRIVE_STATE={"RAW_THROTTLE": 40}, STEERING_TORQUE={"DRIVER_TORQUE": 12, "MAIN_TORQUE": -50},
                      WHEELSPEED_CLEAN={"WHEELSPEED_CLEAN": 100})
    assert CS.vEgoRaw == pytest.approx(69 * CV.KPH_TO_MS)
    assert CS.vEgoCluster == CS.vEgo
    assert (CS.steeringTorque, CS.steeringTorqueEps) == pytest.approx((12, -50))
    assert not CS.gasPressed

    CS = self._update(METER_SPEED={"CLUSTER_SPEED": 73}, PEDAL={"GAS_PEDAL": 0.05})
    assert CS.vEgoCluster == pytest.approx(73 * CV.KPH_TO_MS)
    assert CS.gasPressed

  @pytest.mark.parametrize("direction", [-1, 1])
  def test_driver_turns_against_steering(self, direction):
    for _ in range(3):
      _, steering = self._steer()
    assert steering

    # a short spike isn't the driver
    for torque in (30, 30, 0, 30, 30, 0):
      assert self._steer(DRIVER_TORQUE=torque * direction)[1]

    for _ in range(3):
      CS, steering = self._steer(DRIVER_TORQUE=30 * direction)
    assert CS.steeringPressed and not steering

    # steers again a second after they stop
    released = 0
    while released < 60 and not self._steer()[1]:
      released += 1
    assert 40 < released < 60

  def test_eps_not_steering(self):
    # it isn't asked to
    for _ in range(100):
      assert not self._steer(lat_active=False, LKS_PREPARED=1)[0].steerFaultTemporary

    # it starts a moment after it's asked to, then stops
    for frame in range(150):
      assert not self._steer(LKS_PREPARED=frame < 10 or frame > 110)[0].steerFaultTemporary
    for _ in range(20):
      CS, _ = self._steer(LKS_PREPARED=1)
    assert CS.steerFaultTemporary

    # openpilot stops asking for two seconds, then can try again
    faulted = 0
    while faulted < 110 and self._steer(lat_active=False, LKS_PREPARED=1)[0].steerFaultTemporary:
      faulted += 1
    assert 90 < faulted < 110


class TestBydRelease:
  def test_atto_3_records(self):
    for release in (False, True):
      Params().put_bool("IsReleaseBranch", release)

      assert get_params().dashcamOnly == release


class TestBydSafetyLimits:
  @pytest.mark.parametrize("speed, accel, jump, wheel", [
    (2, 2, 0, 0), (2, 4, 0, 0), (5, 6, 0, 0), (12, 4, 0, 0),  # speeding up in a turn at the limit
    (25, -8, 0, 0), (10, 0, 1.5, 0),  # braking, and a speed that jumps
    (4, 0, 0, -450), (10, 0, 0, 300), (30, 0, 0, 40),  # engaging in a turn past the limit
  ])
  def test_panda_never_refuses_steering(self, speed, accel, jump, wheel):
    """Runs the controller against the panda's own code, with each command landing just after a new speed"""
    CP = get_params()
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    safety = libpanda_py.libpanda
    safety.set_safety_hooks(CP.safetyConfigs[-1].safetyModel.raw, CP.safetyConfigs[-1].safetyParam)
    safety.init_tests()

    CC = car.CarControl.new_message(enabled=True, latActive=True, actuators={"steeringAngleDeg": -500. if wheel < 0 else 500.}).as_reader()
    speed_msg = packer.make_can_msg("WHEELSPEED_CLEAN", 0, {"WHEELSPEED_CLEAN": speed * CV.MS_TO_KPH / 0.69})
    refused, steering = 0, 0
    for frame in range(400):
      angle_msg = packer.make_can_msg("STEER_MODULE_2", 0, {"STEER_ANGLE_2": wheel})
      CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([angle_msg, speed_msg] if frame % 2 == 0 else [angle_msg])])
      can_sends = CI.apply(CC, 0)[1]

      safety.set_timer(frame * 10_000)
      safety.set_controls_allowed(True)
      safety.safety_rx_hook(libpanda_py.make_CANPacket(angle_msg[0], 0, angle_msg[2]))
      if frame % 2 == 0:
        continue

      if frame > 200:
        speed = max(speed + accel * 0.02, 0)
      reading = max(speed + (jump if frame % 34 == 1 else 0), 0)
      speed_msg = packer.make_can_msg("WHEELSPEED_CLEAN", 0, {"WHEELSPEED_CLEAN": reading * CV.MS_TO_KPH / 0.69})
      safety.safety_rx_hook(libpanda_py.make_CANPacket(speed_msg[0], 0, speed_msg[2]))

      for addr, _, dat, bus in can_sends:
        refused += not safety.safety_tx_hook(libpanda_py.make_CANPacket(addr, bus, dat))

      # the wheel follows, and turns back while it isn't steered
      sent = decode(can_sends, "STEERING_MODULE_ADAS")
      if sent["STEER_REQ"] == [1]:
        steering += 1
        wheel += (sent["STEER_ANGLE"][0] - wheel) * 0.13
      else:
        wheel *= 0.96

    assert refused == 0
    assert steering > 80
