import unittest

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car.byd.interface import CarInterface
from opendbc.car.byd.values import CAR, DBC
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.structs import CarControl
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.testing import parameterized


class TestByd(unittest.TestCase):
  def setUp(self):
    CP = CarInterface.get_params(CAR.BYD_ATTO_3, gen_empty_fingerprint(), [], False, False, docs=False)
    self.CI = CarInterface(CP)
    self.CI.update([])  # registers the messages to parse
    self.packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
    self.sent = CANParser(DBC[CP.carFingerprint][Bus.pt], [("STEERING_MODULE_ADAS", 50), ("PCM_BUTTONS", 0)], 0)
    self.nanos = 0

  def _update(self, **msgs):
    self.nanos += 10_000_000
    return self.CI.update([(self.nanos, [self.packer.make_can_msg(name, 0, values) for name, values in msgs.items()])])

  def _steer(self, lat_active=True, **eps):
    """Runs one steering command. Returns the car's state and whether the EPS was asked to steer"""
    CC = CarControl(enabled=True, latActive=lat_active).as_reader()
    for _ in range(2):
      CS = self._update(STEERING_TORQUE=eps)
      self.sent.update([(self.nanos, self.CI.apply(CC, self.nanos)[1])])
    return CS, self.sent.vl["STEERING_MODULE_ADAS"]["STEER_REQ"] == 1

  def test_can_valid_without_cluster_speed(self):
    for _ in range(10):
      self.nanos += 10_000_000
      CS = self.CI.update([(self.nanos, [self.packer.make_can_msg(state.name, cp.bus, {}) for cp in self.CI.can_parsers.values()
                                         for state in cp.message_states.values() if state.name != "METER_SPEED"])])

    assert CS.canValid

  def test_cancel(self):
    CC = CarControl(cruiseControl={"cancel": True}).as_reader()
    pressed = []
    for frame in range(160):
      # the car sends its buttons 20 times a second
      counter = (frame // 5 + 4) % 16
      if frame % 5 == 0:
        self._update(PCM_BUTTONS={"COUNTER": counter})
      for msg in self.CI.apply(CC, self.nanos)[1]:
        if msg[0] == 0x3B0:
          self.sent.update([(self.nanos, [msg])])
          assert self.sent.vl["PCM_BUTTONS"]["ACC_ON_BTN"] == 1
          assert self.sent.vl["PCM_BUTTONS"]["COUNTER"] == (counter + 1) % 16
          pressed.append(frame)

    # once for each of the car's own messages, then let go before the next press
    self.assertEqual(pressed, [20, 25, 60, 65, 100, 105, 140, 145])

  def test_car_state(self):
    # with ACC on, the throttle is open without the driver's foot
    CS = self._update(DRIVE_STATE={"RAW_THROTTLE": 40}, STEERING_TORQUE={"DRIVER_TORQUE": 12, "MAIN_TORQUE": -50},
                      WHEELSPEED_CLEAN={"WHEELSPEED_CLEAN": 100})
    self.assertAlmostEqual(CS.vEgoRaw, 69 * CV.KPH_TO_MS, places=3)
    self.assertAlmostEqual(CS.vEgoCluster, CS.vEgo)
    self.assertAlmostEqual(CS.steeringTorque, 12, places=3)
    self.assertAlmostEqual(CS.steeringTorqueEps, -50, places=3)
    assert not CS.gasPressed

    CS = self._update(METER_SPEED={"CLUSTER_SPEED": 73}, PEDAL={"GAS_PEDAL": 0.05})
    self.assertAlmostEqual(CS.vEgoCluster, 73 * CV.KPH_TO_MS, places=3)
    assert CS.gasPressed

  @parameterized("direction", (-1, 1))
  def test_driver_turns_against_steering(self, direction):
    self.setUp()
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
    while not self._steer()[1]:
      released += 1
      self.assertLess(released, 60)
    self.assertGreater(released, 40)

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
    while self._steer(lat_active=False, LKS_PREPARED=1)[0].steerFaultTemporary:
      faulted += 1
      self.assertLess(faulted, 110)
    self.assertGreater(faulted, 90)


class TestBydSafetyLimits(unittest.TestCase):
  @parameterized("speed, accel, jump, wheel", [
    (2, 2, 0, 0), (2, 4, 0, 0), (5, 6, 0, 0), (12, 4, 0, 0),  # speeding up in a turn at the limit
    (25, -8, 0, 0), (10, 0, 1.5, 0),  # braking, and a speed that jumps
    (4, 0, 0, -450), (10, 0, 0, 300), (30, 0, 0, 40),  # engaging in a turn past the limit
  ])
  def test_panda_never_refuses_steering(self, speed, accel, jump, wheel):
    """Runs the controller against the panda's own code, with each command landing just after a new speed"""
    CP = CarInterface.get_params(CAR.BYD_ATTO_3, gen_empty_fingerprint(), [], False, False, docs=False)
    CI, packer = CarInterface(CP), CANPacker(DBC[CP.carFingerprint][Bus.pt])
    CI.update([])  # registers the messages to parse
    sent = CANParser(DBC[CP.carFingerprint][Bus.pt], [("STEERING_MODULE_ADAS", 50)], 0)
    safety = libsafety_py.libsafety
    safety.set_safety_hooks(CP.safetyConfigs[-1].safetyModel.raw, CP.safetyConfigs[-1].safetyParam)
    safety.init_tests()

    CC = CarControl(enabled=True, latActive=True, actuators={"steeringAngleDeg": -500. if wheel < 0 else 500.}).as_reader()
    speed_msg = packer.make_can_msg("WHEELSPEED_CLEAN", 0, {"WHEELSPEED_CLEAN": speed * CV.MS_TO_KPH / 0.69})
    refused, steering = 0, 0
    for frame in range(400):
      angle_msg = packer.make_can_msg("STEER_MODULE_2", 0, {"STEER_ANGLE_2": wheel})
      CI.update([(frame * 10_000_000, [angle_msg, speed_msg] if frame % 2 == 0 else [angle_msg])])
      can_sends = CI.apply(CC, frame * 10_000_000)[1]

      safety.set_timer(frame * 10_000)
      safety.set_controls_allowed(True)
      safety.safety_rx_hook(libsafety_py.make_CANPacket(angle_msg[0], 0, angle_msg[1]))
      if frame % 2 == 0:
        continue

      if frame > 200:
        speed = max(speed + accel * 0.02, 0)
      reading = max(speed + (jump if frame % 34 == 1 else 0), 0)
      speed_msg = packer.make_can_msg("WHEELSPEED_CLEAN", 0, {"WHEELSPEED_CLEAN": reading * CV.MS_TO_KPH / 0.69})
      safety.safety_rx_hook(libsafety_py.make_CANPacket(speed_msg[0], 0, speed_msg[1]))

      for addr, dat, bus in can_sends:
        refused += not safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus, dat))
      sent.update([(frame * 10_000_000, can_sends)])

      # the wheel follows, and turns back while it isn't steered
      if sent.vl["STEERING_MODULE_ADAS"]["STEER_REQ"]:
        steering += 1
        wheel += (sent.vl["STEERING_MODULE_ADAS"]["STEER_ANGLE"] - wheel) * 0.13
      else:
        wheel *= 0.96

    self.assertEqual(refused, 0)
    self.assertGreater(steering, 80)
