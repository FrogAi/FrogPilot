#!/usr/bin/env python3
import enum
import numpy as np
import unittest

from opendbc.car.lateral import get_max_angle_delta_vm, get_max_angle_vm
from opendbc.car.subaru.carcontroller import get_safety_CP
from opendbc.car.subaru.values import CarControllerParams, SubaruSafetyFlags
from opendbc.car.structs import CarParams
from opendbc.car.vehicle_model import VehicleModel
import opendbc.safety.tests.common as common
from opendbc.safety.tests.libsafety import libsafety_py
from functools import partial


class SubaruMsg(enum.IntEnum):
  Brake_Status      = 0x13c
  CruiseControl     = 0x240
  Throttle          = 0x40
  Steering_Torque   = 0x119
  Steering_2        = 0x11a
  Wheel_Speeds      = 0x13a
  ES_LKAS           = 0x122
  ES_LKAS_ANGLE     = 0x124
  ES_Distance       = 0x221
  ES_Status         = 0x222
  ES_DashStatus     = 0x321
  ES_LKAS_State     = 0x322
  ES_Infotainment   = 0x323

  # FrogPilot variables
  Brake_Pedal       = 0x139


SUBARU_MAIN_BUS = 0
SUBARU_ALT_BUS  = 1
SUBARU_CAM_BUS  = 2


def lkas_tx_msgs(alt_bus, lkas_msg=SubaruMsg.ES_LKAS):
  return [[lkas_msg,                    SUBARU_MAIN_BUS],
          [SubaruMsg.ES_Distance,       alt_bus],
          [SubaruMsg.ES_DashStatus,     SUBARU_MAIN_BUS],
          [SubaruMsg.ES_LKAS_State,     SUBARU_MAIN_BUS],
          [SubaruMsg.ES_Infotainment,   SUBARU_MAIN_BUS]]


def fwd_blacklisted_addr(lkas_msg=SubaruMsg.ES_LKAS):
  return {SUBARU_CAM_BUS: [lkas_msg, SubaruMsg.ES_DashStatus, SubaruMsg.ES_LKAS_State, SubaruMsg.ES_Infotainment]}


class TestSubaruSafetyBase(common.CarSafetyTest):
  DBC = "subaru_global_2017_generated"
  SAFETY_MODEL = CarParams.SafetyModel.subaru

  RELAY_MALFUNCTION_ADDRS = {SUBARU_MAIN_BUS: (SubaruMsg.ES_LKAS, SubaruMsg.ES_DashStatus, SubaruMsg.ES_LKAS_State,
                                               SubaruMsg.ES_Infotainment)}
  FWD_BLACKLISTED_ADDRS = fwd_blacklisted_addr()

  MAX_RT_DELTA = 940

  DRIVER_TORQUE_ALLOWANCE = 60
  DRIVER_TORQUE_FACTOR = 50

  ALT_MAIN_BUS = SUBARU_MAIN_BUS

  INACTIVE_GAS = 1818

  def _torque_driver_msg(self, torque):
    values = {"Steer_Torque_Sensor": torque}
    return self.packer.make_can_msg_safety("Steering_Torque", 0, values)

  def _speed_msg(self, speed):
    values = {s: speed for s in ["FR", "FL", "RR", "RL"]}
    return self.packer.make_can_msg_safety("Wheel_Speeds", self.ALT_MAIN_BUS, values)

  def _user_brake_msg(self, brake):
    values = {"Brake": brake}
    return self.packer.make_can_msg_safety("Brake_Status", self.ALT_MAIN_BUS, values)

  def _user_gas_msg(self, gas):
    values = {"Throttle_Pedal": gas}
    return self.packer.make_can_msg_safety("Throttle", 0, values)

  def _pcm_status_msg(self, enable):
    values = {"Cruise_Activated": enable}
    return self.packer.make_can_msg_safety("CruiseControl", self.ALT_MAIN_BUS, values)


class TestSubaruStockLongitudinalSafetyBase(TestSubaruSafetyBase):
  def _cancel_msg(self, cancel, cruise_throttle=0):
    values = {"Cruise_Cancel": cancel, "Cruise_Throttle": cruise_throttle}
    return self.packer.make_can_msg_safety("ES_Distance", self.ALT_MAIN_BUS, values)

  def test_cancel_message(self):
    # test that we can only send the cancel message (ES_Distance) with inactive throttle (1818) and Cruise_Cancel=1
    for cancel in [True, False]:
      self._generic_limit_safety_check(partial(self._cancel_msg, cancel), self.INACTIVE_GAS, self.INACTIVE_GAS, 0, 2**12, 1, self.INACTIVE_GAS, cancel)


class TestSubaruTorqueSafetyBase(TestSubaruSafetyBase, common.DriverTorqueSteeringSafetyTest, common.SteerRequestCutSafetyTest):
  MAX_RATE_UP = 50
  MAX_RATE_DOWN = 70
  MAX_TORQUE_LOOKUP = [0], [2047]

  # Safety around steering req bit
  MIN_VALID_STEERING_FRAMES = 7
  MAX_INVALID_STEERING_FRAMES = 1
  STEER_STEP = 2

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"LKAS_Output": torque, "LKAS_Request": steer_req}
    return self.packer.make_can_msg_safety("ES_LKAS", SUBARU_MAIN_BUS, values)


class TestSubaruGen1TorqueStockLongitudinalSafety(TestSubaruStockLongitudinalSafetyBase, TestSubaruTorqueSafetyBase):
  TX_MSGS = lkas_tx_msgs(SUBARU_MAIN_BUS)


class TestSubaruGen2TorqueSafetyBase(TestSubaruTorqueSafetyBase):
  ALT_MAIN_BUS = SUBARU_ALT_BUS

  MAX_RATE_UP = 40
  MAX_RATE_DOWN = 40
  MAX_TORQUE_LOOKUP = [0], [1000]


class TestSubaruGen2TorqueStockLongitudinalSafety(TestSubaruStockLongitudinalSafetyBase, TestSubaruGen2TorqueSafetyBase):
  SAFETY_PARAM = SubaruSafetyFlags.GEN2

  TX_MSGS = lkas_tx_msgs(SUBARU_ALT_BUS)


class TestSubaruAngleSafetyBase(TestSubaruSafetyBase, common.AngleSteeringSafetyTest):
  STEER_ANGLE_MAX = 450
  DEG_TO_CAN = 100

  LATERAL_FREQUENCY = 50

  cnt_angle_cmd = 0

  def setUp(self):
    super().setUp()
    self.VM = VehicleModel(get_safety_CP())
    self.params = CarControllerParams(get_safety_CP())

  def _get_steer_cmd_angle_max(self, speed):
    return get_max_angle_vm(max(speed, 1), self.VM, self.params)

  def _speed_msg(self, speed):
    values = {s: speed * 3.6 for s in ["FR", "FL", "RR", "RL"]}
    return self.packer.make_can_msg_safety("Wheel_Speeds", self.ALT_MAIN_BUS, values)

  def _angle_cmd_msg(self, angle, enabled, increment_timer=True):
    values = {"LKAS_Output": angle, "LKAS_Request": enabled, "SET_3": 3}
    if increment_timer:
      self.safety.set_timer(self.cnt_angle_cmd * int(1e6 / self.LATERAL_FREQUENCY))
      self.__class__.cnt_angle_cmd += 1
    return self.packer.make_can_msg_safety("ES_LKAS_ANGLE", SUBARU_MAIN_BUS, values)

  def _angle_meas_msg(self, angle):
    values = {"Steering_Angle": angle}
    return self.packer.make_can_msg_safety("Steering_2", SUBARU_MAIN_BUS, values)

  def _pcm_status_msg(self, enable):
    values = {"Cruise_Activated": enable}
    return self.packer.make_can_msg_safety("ES_Status", self.ALT_MAIN_BUS, values)

  def test_angle_cmd_when_enabled(self):
    for speed in np.linspace(0, 50, 101):
      self._reset_speed_measurement(speed)
      # the wheel speeds come in steps of 0.057 km/h
      self.assertAlmostEqual(speed, self.safety.get_vehicle_speed_min(), delta=0.02)

      # safety takes 1 m/s off the speed
      limit_speed = max(self.safety.get_vehicle_speed_min() - 1, 1)
      for sign in (-1, 1):
        for jerk in (False, True):
          limit = (get_max_angle_delta_vm if jerk else get_max_angle_vm)(limit_speed, self.VM, self.params)
          # either side of the limit, with the safety's tolerance of one unit
          for offset, allowed in ((-1, True), (2, False)):
            angle_can = int(limit * self.DEG_TO_CAN) + offset
            if angle_can <= self.STEER_ANGLE_MAX * self.DEG_TO_CAN:
              with self.subTest(speed=speed, sign=sign, jerk=jerk, offset=offset):
                self.safety.set_controls_allowed(True)
                self.safety.set_desired_angle_last(0 if jerk else angle_can * sign)
                self.assertEqual(allowed, self._tx(self._angle_cmd_msg(angle_can / self.DEG_TO_CAN * sign, True)))


class TestSubaruGen2AngleStockLongitudinalSafety(TestSubaruStockLongitudinalSafetyBase, TestSubaruAngleSafetyBase):
  ALT_MAIN_BUS = SUBARU_ALT_BUS
  SAFETY_PARAM = SubaruSafetyFlags.GEN2 | SubaruSafetyFlags.LKAS_ANGLE

  TX_MSGS = lkas_tx_msgs(SUBARU_ALT_BUS, SubaruMsg.ES_LKAS_ANGLE)
  RELAY_MALFUNCTION_ADDRS = {SUBARU_MAIN_BUS: (SubaruMsg.ES_LKAS_ANGLE, SubaruMsg.ES_DashStatus, SubaruMsg.ES_LKAS_State,
                                               SubaruMsg.ES_Infotainment)}
  FWD_BLACKLISTED_ADDRS = fwd_blacklisted_addr(SubaruMsg.ES_LKAS_ANGLE)

  def test_only_steering_sets_measured_angle(self):
    self._reset_speed_measurement(10)
    self.assertEqual((0, 0), (self.safety.get_angle_meas_min(), self.safety.get_angle_meas_max()))

  def test_rx_checks(self):
    checks = {m.addr: (m.len, m.frequency, m.max_counter, m.ignore_checksum) for _, m, _ in self._rx_check_builders()}
    self.assertEqual((8, 20, 15, False), checks[SubaruMsg.ES_Status])
    self.assertEqual((8, 50, 15, False), checks[SubaruMsg.Steering_2])


# FrogPilot variables
class TestSubaruRaisedTorqueSafetyBase(TestSubaruTorqueSafetyBase):
  def test_raised_torque_release_build(self):
    self.safety = libsafety_py.ffi.dlopen(libsafety_py._build_libsafety(release=True))
    self.safety.set_safety_hooks(self.SAFETY_MODEL, self.SAFETY_PARAM)

    self.test_steer_safety_check()


class TestSubaruGen1RaisedTorqueSafety(TestSubaruRaisedTorqueSafetyBase, TestSubaruGen1TorqueStockLongitudinalSafety):
  MAX_TORQUE_LOOKUP = [0], [3071]

  SAFETY_PARAM = SubaruSafetyFlags.RAISED_TORQUE


class TestSubaruGen1SNGSafety(TestSubaruGen1TorqueStockLongitudinalSafety):
  SAFETY_PARAM = SubaruSafetyFlags.SNG

  RELAY_MALFUNCTION_ADDRS = {**TestSubaruSafetyBase.RELAY_MALFUNCTION_ADDRS, SUBARU_CAM_BUS: (SubaruMsg.Brake_Pedal,)}

  TX_MSGS = lkas_tx_msgs(SUBARU_MAIN_BUS) + [[SubaruMsg.Brake_Pedal, SUBARU_CAM_BUS]]

  def _car_msg(self, **values):
    return self.packer.make_can_msg_safety("Brake_Pedal", SUBARU_MAIN_BUS, values)

  def _copy_msg(self, **values):
    # packed without a counter, it would use up the one of the car's next message
    values = {"COUNTER": self.packer.counters[SubaruMsg.Brake_Pedal], "Speed": 3, **values}

    return self.packer.make_can_msg_safety("Brake_Pedal", SUBARU_CAM_BUS, values)

  def _forwards(self, car_msg):
    fwd_bus = self.safety.safety_fwd_hook(SUBARU_MAIN_BUS, SubaruMsg.Brake_Pedal)
    self._rx(car_msg)

    return fwd_bus == SUBARU_CAM_BUS

  def test_bad_car_msg(self):
    self._rx(self._car_msg())
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._copy_msg()))

    # it uses up the copy's turn like a good one
    bad_msg = self._car_msg()
    bad_msg[0].data[0] ^= 1

    self.assertFalse(self._forwards(bad_msg))
    self.assertTrue(self._forwards(self._car_msg()))

  def test_copy_bits(self):
    # only the brakes, the counter, and the speed are checked, and every bit of them is
    sigs = self.packer.dbc.addr_to_msg[SubaruMsg.Brake_Pedal].sigs

    checked_bits = {bit for name in ("Brake_Lights", "Brake_Pedal", "COUNTER", "Speed") for bit in range(sigs[name].lsb, sigs[name].lsb + sigs[name].size)}

    self.safety.set_controls_allowed(True)

    for brakes in ({"Brake_Lights": 1, "Brake_Pedal": 0x5A5}, {"Brake_Lights": 0, "Brake_Pedal": 0xA5A}):
      self._rx(self._car_msg(**brakes))
      copy = self._copy_msg(**brakes)

      for bit in range(64):
        copy[0].data[bit // 8] ^= 1 << (bit % 8)
        self.assertEqual(bit not in checked_bits, self._tx(copy), (brakes, bit))
        copy[0].data[bit // 8] ^= 1 << (bit % 8)

  def test_copy_only_when_stopped_and_allowed(self):
    self._rx(self._car_msg())

    for controls_allowed, speed, allowed in ((False, 0, False), (True, 0, True), (True, 1, False)):
      self._rx(self._speed_msg(speed))
      self.safety.set_controls_allowed(controls_allowed)

      self.assertEqual(allowed, self._tx(self._copy_msg()), (controls_allowed, speed))

  def test_copy_replaces_car_msg(self):
    self.safety.set_controls_allowed(True)

    for copies, forwarded in ((0, True), (1, False), (1, False), (0, True), (2, False), (0, True), (0, True)):
      for _ in range(copies):
        self.assertTrue(self._tx(self._copy_msg()))

      self.assertEqual(forwarded, self._forwards(self._car_msg()))

  def test_fwd_hook_after_copy(self):
    self._rx(self._car_msg())
    self.safety.set_controls_allowed(True)

    copy = self._copy_msg()

    for bus, fwd_bus, blocked_addrs in ((SUBARU_MAIN_BUS, SUBARU_CAM_BUS, [SubaruMsg.Brake_Pedal]),
                                        (SUBARU_CAM_BUS, SUBARU_MAIN_BUS, self.FWD_BLACKLISTED_ADDRS[SUBARU_CAM_BUS])):
      for addr in self.SCANNED_ADDRS:
        self.assertTrue(self._tx(copy))
        self.assertEqual(addr not in blocked_addrs, self.safety.safety_fwd_hook(bus, addr) == fwd_bus, (bus, hex(addr)))

  def test_late_copy(self):
    self._rx(self._car_msg())
    self.safety.set_controls_allowed(True)

    # once for each counter
    for _ in range(16):
      copy = self._copy_msg()

      self.assertTrue(self._tx(copy))
      self.assertFalse(self._forwards(self._car_msg()))
      self.assertFalse(self._tx(copy))

  def test_other_cars(self):
    gen2_angle = SubaruSafetyFlags.GEN2 | SubaruSafetyFlags.LKAS_ANGLE

    for param in (0, SubaruSafetyFlags.GEN2, SubaruSafetyFlags.GEN2 | SubaruSafetyFlags.SNG, gen2_angle, gen2_angle | SubaruSafetyFlags.SNG):
      self.safety.set_safety_hooks(self.SAFETY_MODEL, param)
      self._rx(self._car_msg())
      self.safety.set_controls_allowed(True)

      self.assertFalse(self._tx(self._copy_msg()), param)
      self.assertTrue(self._forwards(self._car_msg()), param)

  def test_refused_copy(self):
    self._rx(self._car_msg())
    self.safety.set_controls_allowed(True)

    self.assertFalse(self._tx(self._copy_msg(Speed=0)))
    self.assertTrue(self._forwards(self._car_msg()))

    # the one that went out before it still takes its turn
    self.assertTrue(self._tx(self._copy_msg()))
    self.assertFalse(self._tx(self._copy_msg(Speed=0)))
    self.assertFalse(self._forwards(self._car_msg()))

  def test_release_build(self):
    self.safety = libsafety_py.ffi.dlopen(libsafety_py._build_libsafety(release=True))
    self.safety.set_safety_hooks(self.SAFETY_MODEL, self.SAFETY_PARAM)
    self._rx(self._car_msg())
    self.safety.set_controls_allowed(True)

    self.assertTrue(self._tx(self._copy_msg()))
    self.assertFalse(self._forwards(self._car_msg()))

  def test_rx_checks(self):
    checks = {m.addr: (m.len, m.frequency, m.max_counter, m.ignore_checksum) for _, m, _ in self._rx_check_builders()}
    self.assertEqual((8, 50, 15, False), checks[SubaruMsg.Brake_Pedal])


class TestSubaruGen1RaisedTorqueSNGSafety(TestSubaruGen1RaisedTorqueSafety, TestSubaruGen1SNGSafety):
  SAFETY_PARAM = SubaruSafetyFlags.RAISED_TORQUE | SubaruSafetyFlags.SNG


class TestSubaruGen2AngleRaisedTorqueSafety(TestSubaruGen2AngleStockLongitudinalSafety):
  SAFETY_PARAM = SubaruSafetyFlags.GEN2 | SubaruSafetyFlags.LKAS_ANGLE | SubaruSafetyFlags.RAISED_TORQUE


class TestSubaruGen2RaisedTorqueSafety(TestSubaruRaisedTorqueSafetyBase, TestSubaruGen2TorqueStockLongitudinalSafety):
  MAX_RATE_DOWN = 50
  MAX_RATE_UP = 35

  MAX_TORQUE_LOOKUP = [0], [1500]

  SAFETY_PARAM = SubaruSafetyFlags.GEN2 | SubaruSafetyFlags.RAISED_TORQUE


if __name__ == "__main__":
  unittest.main()
