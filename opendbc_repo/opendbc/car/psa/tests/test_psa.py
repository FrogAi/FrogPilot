import unittest

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.fw_versions import match_fw_to_car
from opendbc.car.psa.interface import CarInterface
from opendbc.car.psa.values import CAR, DBC
from opendbc.car.structs import CarControl, CarParams
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.testing import parameterized


class TestPsa(unittest.TestCase):
  @parameterized("car_model, angle_bus", [(CAR.PSA_PEUGEOT_208, 0), (CAR.PSA_PEUGEOT_508, 2)])
  def test_car_state_matches_panda(self, car_model, angle_bus):
    CP = CarInterface.get_non_essential_params(car_model)
    CI, packer = CarInterface(CP), CANPacker(DBC[car_model][Bus.pt])
    CI.update([])  # registers the messages to parse
    safety = libsafety_py.libsafety
    safety.set_safety_hooks(CP.safetyConfigs[0].safetyModel.raw, CP.safetyConfigs[0].safetyParam)
    safety.init_tests()

    # the engine's throttle isn't the driver's foot
    for speed, angle, throttle, gas in ((0, 12.3, 40, 0), (50, -45.6, 0, 5)):
      for _ in range(6):  # as many as the panda keeps
        msgs = [packer.make_can_msg("DRIVER", 2, {"GAS_PEDAL": gas}), packer.make_can_msg("Dyn_CMM", 0, {"P002_Com_rAPP": throttle}),
                packer.make_can_msg("HS2_DYN_ABR_38D", 0, {"VITESSE_VEHICULE_ROUES": speed}),
                packer.make_can_msg("STEERING_ALT", angle_bus, {"ANGLE": angle}), packer.make_can_msg("STEERING_ALT", 2 - angle_bus, {"ANGLE": 90})]
        CS = CI.update([(0, msgs)])
        for addr, dat, bus in msgs:
          safety.safety_rx_hook(libsafety_py.make_CANPacket(addr, bus, dat))

      self.assertAlmostEqual(CS.steeringAngleDeg, angle, places=3)
      self.assertEqual((safety.get_angle_meas_min(), safety.get_angle_meas_max()), (round(angle * 10), round(angle * 10)))
      self.assertAlmostEqual(CS.vEgoRaw, speed * CV.KPH_TO_MS, places=3)
      self.assertEqual((CS.standstill, safety.get_vehicle_moving()), (speed == 0, speed > 0))
      self.assertEqual((CS.gasPressed, safety.get_gas_pressed_prev()), (gas > 0, gas > 0))

  @parameterized("is_release", (False, True))
  def test_only_508_steers(self, is_release):
    dashcam = {car: CarInterface.get_params(car, gen_empty_fingerprint(), [], False, is_release, docs=False).dashcamOnly for car in CAR}
    self.assertEqual(dashcam, {CAR.PSA_PEUGEOT_208: True, CAR.PSA_PEUGEOT_508: is_release})

  @parameterized("wmi, line, year, expected", [
    ("VR3", "F", "J", {CAR.PSA_PEUGEOT_508}), ("VR3", "F", "L", {CAR.PSA_PEUGEOT_508}),
    ("VR3", "F", "M", set()), ("VXK", "F", "K", set()),  # can be a 308 or 408, and an Opel
    ("VR3", "U", "M", {CAR.PSA_PEUGEOT_208}), ("VXK", "U", "M", {CAR.PSA_PEUGEOT_208}),
  ])
  def test_vin_match(self, wmi, line, year, expected):
    fw = [CarParams.CarFw(ecu=CarParams.Ecu.abs, address=0x6ad, brand="psa", fwVersion=b"0" * 18)]
    _, matches = match_fw_to_car(fw, f"{wmi}{line}00000{year}0000000", log=False)
    self.assertEqual(matches, expected)


class TestPsaSteering(unittest.TestCase):
  """Runs the controller against the panda's own code"""

  def setUp(self):
    CP = CarInterface.get_non_essential_params(CAR.PSA_PEUGEOT_508)
    self.CI = CarInterface(CP)
    self.CI.update([])  # registers the messages to parse
    self.packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
    self.sent = CANParser(DBC[CP.carFingerprint][Bus.pt], [("LANE_KEEP_ASSIST", 20)], 0)
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(CP.safetyConfigs[0].safetyModel.raw, CP.safetyConfigs[0].safetyParam)
    self.safety.init_tests()

    self.eps_active = False
    self.frame = 0
    self.refused = 0
    self.wheel = 0.

  def _step(self, speed, target, lat_active=True, driver_torque=0):
    """Runs 10 ms with an EPS that steers once it's asked to and lets go when the driver turns the wheel. Returns the last command"""
    nanos = self.frame * 10_000_000
    msgs = [self.packer.make_can_msg("IS_DAT_DIRA", 0, {"EPS_STATE_LKA": 2 + self.eps_active}),
            self.packer.make_can_msg("STEERING", 0, {"DRIVER_TORQUE": driver_torque}),
            self.packer.make_can_msg("STEERING_ALT", 2, {"ANGLE": self.wheel})]
    if self.frame % 4 == 0:
      msgs.append(self.packer.make_can_msg("HS2_DYN_ABR_38D", 0, {"VITESSE_VEHICULE_ROUES": speed * CV.MS_TO_KPH}))
    self.CI.update([(nanos, msgs)])
    CC = CarControl(enabled=True, latActive=lat_active, actuators={"steeringAngleDeg": target}).as_reader()
    can_sends = self.CI.apply(CC, nanos)[1]

    self.safety.set_timer(self.frame * 10_000)
    self.safety.set_controls_allowed(True)
    for addr, dat, bus in msgs:
      self.safety.safety_rx_hook(libsafety_py.make_CANPacket(addr, bus, dat))
    for addr, dat, bus in can_sends:
      self.refused += not self.safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus, dat))

    self.sent.update([(nanos, can_sends)])
    cmd = self.sent.vl["LANE_KEEP_ASSIST"]
    self.eps_active = cmd["TORQUE_FACTOR"] > 0 and driver_torque == 0 and (self.eps_active or cmd["STATUS"] == 4)
    if self.eps_active:
      self.wheel += (cmd["SET_ANGLE"] - self.wheel) * 0.13
    self.frame += 1
    return cmd

  def test_driver_turns_against_steering(self):
    for _ in range(100):
      self._step(20, 10)
    assert self.eps_active

    # the command follows the wheel without torque
    for frame in range(100):
      self.wheel -= 0.2
      cmd = self._step(20, 10, driver_torque=-3)
      if frame >= 10:
        self.assertEqual(cmd["TORQUE_FACTOR"], 0)
        self.assertAlmostEqual(cmd["SET_ANGLE"], self.wheel, delta=1)

    # and steers again from where the driver left it
    left_at = self.wheel
    for _ in range(30):
      cmd = self._step(20, 10)
      if self.eps_active:
        break
    assert self.eps_active
    self.assertAlmostEqual(cmd["SET_ANGLE"], left_at, delta=0.1)
    self.assertEqual(self.refused, 0)

  @parameterized("speed, accel, wheel", [
    (2, 4, 0), (12, 4, 0), (25, -8, 0),  # speeding up and braking in a turn at the limit
    (10, 0, 300), (30, 0, 40),  # engaging in a turn past the limit
  ])
  def test_panda_never_refuses_steering(self, speed, accel, wheel):
    self.setUp()
    self.wheel = wheel
    steering = 0
    for frame in range(460):
      if frame > 260:
        speed += accel * 0.01
      self._step(speed, 500, lat_active=frame >= 60)
      steering += self.eps_active
      # the wheel turns back while nothing steers it
      if frame >= 60 and not self.eps_active:
        self.wheel *= 0.98

    self.assertEqual(self.refused, 0)
    self.assertGreater(steering, 250)
