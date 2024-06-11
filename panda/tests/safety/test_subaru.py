#!/usr/bin/env python3
import enum
import numpy as np
import unittest
from openpilot.selfdrive.car.lateral import get_max_angle_delta_vm, get_max_angle_vm
from openpilot.selfdrive.car.subaru.carcontroller import get_safety_CP
from openpilot.selfdrive.car.subaru.values import CarControllerParams
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel
from panda import Panda
from panda.tests.libpanda import libpanda_py
import panda.tests.safety.common as common
from panda.tests.safety.common import CANPackerPanda, VEHICLE_SPEED_FACTOR
from functools import partial

# the safety limits with the speed it measured, less this
ANGLE_SPEED_FUDGE = 0.99  # m/s

class SubaruMsg(enum.IntEnum):
  Brake_Status      = 0x13c
  CruiseControl     = 0x240
  Throttle          = 0x40
  Steering_Torque   = 0x119
  Wheel_Speeds      = 0x13a
  ES_LKAS           = 0x122
  ES_LKAS_ANGLE     = 0x124
  ES_Brake          = 0x220
  ES_Distance       = 0x221
  ES_Status         = 0x222
  ES_DashStatus     = 0x321
  ES_LKAS_State     = 0x322
  ES_Infotainment   = 0x323
  ES_UDS_Request    = 0x787
  ES_HighBeamAssist = 0x121
  ES_STATIC_1       = 0x22a
  ES_STATIC_2       = 0x325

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

def long_tx_msgs(alt_bus):
  return [[SubaruMsg.ES_Brake,          alt_bus],
          [SubaruMsg.ES_Status,         alt_bus]]

def gen2_long_additional_tx_msgs():
  return [[SubaruMsg.ES_UDS_Request,    SUBARU_CAM_BUS],
          [SubaruMsg.ES_HighBeamAssist, SUBARU_MAIN_BUS],
          [SubaruMsg.ES_STATIC_1,       SUBARU_MAIN_BUS],
          [SubaruMsg.ES_STATIC_2,       SUBARU_MAIN_BUS]]

def fwd_blacklisted_addr(lkas_msg=SubaruMsg.ES_LKAS):
  return {SUBARU_CAM_BUS: [lkas_msg, SubaruMsg.ES_DashStatus, SubaruMsg.ES_LKAS_State, SubaruMsg.ES_Infotainment]}

class TestSubaruSafetyBase(common.PandaCarSafetyTest):
  FLAGS = 0
  STANDSTILL_THRESHOLD = 0 # kph
  RELAY_MALFUNCTION_ADDRS = {SUBARU_MAIN_BUS: (SubaruMsg.ES_LKAS,)}
  FWD_BUS_LOOKUP = {SUBARU_MAIN_BUS: SUBARU_CAM_BUS, SUBARU_CAM_BUS: SUBARU_MAIN_BUS}
  FWD_BLACKLISTED_ADDRS = fwd_blacklisted_addr()

  MAX_RT_DELTA = 940
  RT_INTERVAL = 250000

  DRIVER_TORQUE_ALLOWANCE = 60
  DRIVER_TORQUE_FACTOR = 50

  ALT_MAIN_BUS = SUBARU_MAIN_BUS
  ALT_CAM_BUS = SUBARU_CAM_BUS

  DEG_TO_CAN = 100

  INACTIVE_GAS = 1818

  def setUp(self):
    self.packer = CANPackerPanda("subaru_global_2017_generated")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_SUBARU, self.FLAGS)
    self.safety.init_tests()

  def _set_prev_torque(self, t):
    self.safety.set_desired_torque_last(t)
    self.safety.set_rt_torque_last(t)

  def _torque_driver_msg(self, torque):
    values = {"Steer_Torque_Sensor": torque}
    return self.packer.make_can_msg_panda("Steering_Torque", 0, values)

  def _speed_msg(self, speed):
    values = {s: speed for s in ["FR", "FL", "RR", "RL"]}
    return self.packer.make_can_msg_panda("Wheel_Speeds", self.ALT_MAIN_BUS, values)

  def _angle_meas_msg(self, angle):
    values = {"Steering_Angle": angle}
    return self.packer.make_can_msg_panda("Steering_2", 0, values)

  def _user_brake_msg(self, brake):
    values = {"Brake": brake}
    return self.packer.make_can_msg_panda("Brake_Status", self.ALT_MAIN_BUS, values)

  def _user_gas_msg(self, gas):
    values = {"Throttle_Pedal": gas}
    return self.packer.make_can_msg_panda("Throttle", 0, values)

  def _pcm_status_msg(self, enable):
    values = {"Cruise_Activated": enable}
    return self.packer.make_can_msg_panda("CruiseControl", self.ALT_MAIN_BUS, values)


class TestSubaruStockLongitudinalSafetyBase(TestSubaruSafetyBase):
  def _cancel_msg(self, cancel, cruise_throttle=0):
    values = {"Cruise_Cancel": cancel, "Cruise_Throttle": cruise_throttle}
    return self.packer.make_can_msg_panda("ES_Distance", self.ALT_MAIN_BUS, values)

  def test_cancel_message(self):
    # test that we can only send the cancel message (ES_Distance) with inactive throttle (1818) and Cruise_Cancel=1
    for cancel in [True, False]:
      self._generic_limit_safety_check(partial(self._cancel_msg, cancel), self.INACTIVE_GAS, self.INACTIVE_GAS, 0, 2**12, 1, self.INACTIVE_GAS, cancel)


class TestSubaruLongitudinalSafetyBase(TestSubaruSafetyBase, common.LongitudinalGasBrakeSafetyTest):
  MIN_GAS = 808
  MAX_GAS = 3400
  INACTIVE_GAS = 1818
  MAX_POSSIBLE_GAS = 2**13

  MIN_BRAKE = 0
  MAX_BRAKE = 600
  MAX_POSSIBLE_BRAKE = 2**16

  MIN_RPM = 0
  MAX_RPM = 3600
  MAX_POSSIBLE_RPM = 2**13

  FWD_BLACKLISTED_ADDRS = {2: [SubaruMsg.ES_LKAS, SubaruMsg.ES_Brake, SubaruMsg.ES_Distance,
                               SubaruMsg.ES_Status, SubaruMsg.ES_DashStatus,
                               SubaruMsg.ES_LKAS_State, SubaruMsg.ES_Infotainment]}

  def test_rpm_safety_check(self):
    self._generic_limit_safety_check(self._send_rpm_msg, self.MIN_RPM, self.MAX_RPM, 0, self.MAX_POSSIBLE_RPM, 1)

  def _send_brake_msg(self, brake):
    values = {"Brake_Pressure": brake}
    return self.packer.make_can_msg_panda("ES_Brake", self.ALT_MAIN_BUS, values)

  def _send_gas_msg(self, gas):
    values = {"Cruise_Throttle": gas}
    return self.packer.make_can_msg_panda("ES_Distance", self.ALT_MAIN_BUS, values)

  def _send_rpm_msg(self, rpm):
    values = {"Cruise_RPM": rpm}
    return self.packer.make_can_msg_panda("ES_Status", self.ALT_MAIN_BUS, values)


class TestSubaruTorqueSafetyBase(TestSubaruSafetyBase, common.DriverTorqueSteeringSafetyTest, common.SteerRequestCutSafetyTest):
  MAX_RATE_UP = 50
  MAX_RATE_DOWN = 70
  MAX_TORQUE = 2047

  # Safety around steering req bit
  MIN_VALID_STEERING_FRAMES = 7
  MAX_INVALID_STEERING_FRAMES = 1
  MIN_VALID_STEERING_RT_INTERVAL = 144000

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"LKAS_Output": torque, "LKAS_Request": steer_req}
    return self.packer.make_can_msg_panda("ES_LKAS", SUBARU_MAIN_BUS, values)


class TestSubaruGen1TorqueStockLongitudinalSafety(TestSubaruStockLongitudinalSafetyBase, TestSubaruTorqueSafetyBase):
  FLAGS = 0
  TX_MSGS = lkas_tx_msgs(SUBARU_MAIN_BUS)


class TestSubaruGen2TorqueSafetyBase(TestSubaruTorqueSafetyBase):
  ALT_MAIN_BUS = SUBARU_ALT_BUS
  ALT_CAM_BUS = SUBARU_ALT_BUS

  MAX_RATE_UP = 40
  MAX_RATE_DOWN = 40
  MAX_TORQUE = 1000


class TestSubaruGen2TorqueStockLongitudinalSafety(TestSubaruStockLongitudinalSafetyBase, TestSubaruGen2TorqueSafetyBase):
  FLAGS = Panda.FLAG_SUBARU_GEN2
  TX_MSGS = lkas_tx_msgs(SUBARU_ALT_BUS)


class TestSubaruGen1LongitudinalSafety(TestSubaruLongitudinalSafetyBase, TestSubaruTorqueSafetyBase):
  FLAGS = Panda.FLAG_SUBARU_LONG
  TX_MSGS = lkas_tx_msgs(SUBARU_MAIN_BUS) + long_tx_msgs(SUBARU_MAIN_BUS)


class TestSubaruGen2LongitudinalSafety(TestSubaruLongitudinalSafetyBase, TestSubaruGen2TorqueSafetyBase):
  FLAGS = Panda.FLAG_SUBARU_LONG | Panda.FLAG_SUBARU_GEN2
  TX_MSGS = lkas_tx_msgs(SUBARU_ALT_BUS) + long_tx_msgs(SUBARU_ALT_BUS) + gen2_long_additional_tx_msgs()

  def _rdbi_msg(self, did: int):
    return b'\x03\x22' + did.to_bytes(2) + b'\x00\x00\x00\x00'

  def _es_uds_msg(self, msg: bytes):
    return libpanda_py.make_CANPacket(SubaruMsg.ES_UDS_Request, 2, msg)

  def test_es_uds_message(self):
    tester_present = b'\x02\x3E\x80\x00\x00\x00\x00\x00'
    not_tester_present = b"\x03\xAA\xAA\x00\x00\x00\x00\x00"

    button_did = 0x1130

    # Tester present is allowed for gen2 long to keep eyesight disabled
    self.assertTrue(self._tx(self._es_uds_msg(tester_present)))

    # Non-Tester present is not allowed
    self.assertFalse(self._tx(self._es_uds_msg(not_tester_present)))

    # Only button_did is allowed to be read via UDS
    for did in range(0xFFFF):
      should_tx = (did == button_did)
      self.assertEqual(self._tx(self._es_uds_msg(self._rdbi_msg(did))), should_tx)

    # any other msg is not allowed
    for sid in range(0xFF):
      msg = b'\x03' + sid.to_bytes(1) + b'\x00' * 6
      self.assertFalse(self._tx(self._es_uds_msg(msg)))


class TestSubaruAngleSafetyBase(TestSubaruSafetyBase, common.AngleSteeringSafetyTest):
  STEER_ANGLE_MAX = 450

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
    return self.packer.make_can_msg_panda("Wheel_Speeds", self.ALT_MAIN_BUS, values)

  def _angle_cmd_msg(self, angle, enabled, increment_timer=True):
    values = {"LKAS_Output": angle, "LKAS_Request": enabled, "SET_3": 3}
    if increment_timer:
      self.safety.set_timer(self.cnt_angle_cmd * int(1e6 / self.LATERAL_FREQUENCY))
      self.__class__.cnt_angle_cmd += 1
    return self.packer.make_can_msg_panda("ES_LKAS_ANGLE", SUBARU_MAIN_BUS, values)

  def _pcm_status_msg(self, enable):
    values = {"Cruise_Activated": enable}
    return self.packer.make_can_msg_panda("ES_Status", self.ALT_MAIN_BUS, values)

  def _reset_limit_speed(self, speed):
    self._reset_speed_measurement(speed)
    measured_speed = self.safety.get_vehicle_speed_min() / VEHICLE_SPEED_FACTOR
    # the wheel speeds come in steps of 0.057 km/h
    self.assertAlmostEqual(speed, measured_speed, delta=0.02)
    return max(measured_speed - ANGLE_SPEED_FUDGE, 1)

  def test_required_messages(self):
    self._check_required_msgs([self._angle_meas_msg(0), self._pcm_status_msg(False), self._speed_msg(0), self._torque_driver_msg(0),
                               self._user_brake_msg(False), self._user_gas_msg(0)])

  def test_angle_cmd_when_enabled(self):
    for speed in np.linspace(0, 50, 101):
      limit_speed = self._reset_limit_speed(speed)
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

  def test_cruise_control_msg_ignored(self):
    # only ES_Status says whether these cars' cruise is on
    self._rx(self.packer.make_can_msg_panda("CruiseControl", self.ALT_MAIN_BUS, {"Cruise_Activated": 1}))
    self.assertFalse(self.safety.get_controls_allowed())

  def test_first_angle_cmd(self):
    # the first command is limited from the last measurement, not from the last angle openpilot sent while off
    for speed in (5, 15, 25):
      limit_speed = self._reset_limit_speed(speed)
      for offset, allowed in ((-1, True), (2, False)):
        self._reset_angle_measurement(10)
        self._rx(self._angle_meas_msg(11))

        self.safety.set_controls_allowed(False)
        self.assertTrue(self._tx(self._angle_cmd_msg(10, False)))

        self.safety.set_controls_allowed(True)
        max_delta_can = int(get_max_angle_delta_vm(limit_speed, self.VM, self.params) * self.DEG_TO_CAN) + offset
        self.assertEqual(allowed, self._tx(self._angle_cmd_msg(11 - max_delta_can / self.DEG_TO_CAN, True)))

  def test_max_inactive_angle(self):
    # a wheel turned past STEER_ANGLE_MAX is met with the largest angle openpilot sends
    for sign in (-1, 1):
      self._reset_angle_measurement(500 * sign)
      self.assertTrue(self._tx(self._angle_cmd_msg(self.STEER_ANGLE_MAX * sign, False)))
      self.assertFalse(self._tx(self._angle_cmd_msg(500 * sign, False)))


class TestSubaruGen2AngleStockLongitudinalSafety(TestSubaruStockLongitudinalSafetyBase, TestSubaruAngleSafetyBase):
  ALT_MAIN_BUS = SUBARU_ALT_BUS
  ALT_CAM_BUS = SUBARU_ALT_BUS

  FLAGS = Panda.FLAG_SUBARU_GEN2 | Panda.FLAG_SUBARU_LKAS_ANGLE
  TX_MSGS = lkas_tx_msgs(SUBARU_ALT_BUS, SubaruMsg.ES_LKAS_ANGLE)
  RELAY_MALFUNCTION_ADDRS = {SUBARU_MAIN_BUS: (SubaruMsg.ES_LKAS_ANGLE, SubaruMsg.ES_DashStatus, SubaruMsg.ES_LKAS_State,
                                               SubaruMsg.ES_Infotainment)}
  FWD_BLACKLISTED_ADDRS = fwd_blacklisted_addr(SubaruMsg.ES_LKAS_ANGLE)

  def test_longitudinal_flag(self):
    # openpilot never controls the gas in this mode, so the longitudinal flag allows nothing more
    self.safety.set_safety_hooks(Panda.SAFETY_SUBARU, self.FLAGS | Panda.FLAG_SUBARU_LONG)
    self.test_cancel_message()


# FrogPilot variables
class TestSubaruGen1RaisedTorqueLongitudinalSafety(TestSubaruGen1LongitudinalSafety):
  MAX_TORQUE = 3071

  FLAGS = Panda.FLAG_SUBARU_LONG | Panda.FLAG_SUBARU_RAISED_TORQUE


class TestSubaruGen1RaisedTorqueSafety(TestSubaruGen1TorqueStockLongitudinalSafety):
  MAX_TORQUE = 3071

  FLAGS = Panda.FLAG_SUBARU_RAISED_TORQUE


class TestSubaruGen1SNGSafety(TestSubaruGen1TorqueStockLongitudinalSafety):
  next_counter = 0

  FLAGS = Panda.FLAG_SUBARU_SNG

  RELAY_MALFUNCTION_ADDRS = {**TestSubaruSafetyBase.RELAY_MALFUNCTION_ADDRS, SUBARU_CAM_BUS: (SubaruMsg.Brake_Pedal,)}

  TX_MSGS = lkas_tx_msgs(SUBARU_MAIN_BUS) + [[SubaruMsg.Brake_Pedal, SUBARU_CAM_BUS]]

  def _car_msg(self, **values):
    msg = self.packer.make_can_msg_panda("Brake_Pedal", SUBARU_MAIN_BUS, values)

    self.next_counter = (msg[0].data[1] + 1) % 16

    return msg

  def _copy_msg(self, bus=SUBARU_CAM_BUS, **values):
    # packed without a counter, it would use up the one of the car's next message
    values = {"COUNTER": self.next_counter, "Speed": 3, **values}

    return self.packer.make_can_msg_panda("Brake_Pedal", bus, values)

  def _forwards(self, car_msg):
    fwd_bus = self.safety.safety_fwd_hook(SUBARU_MAIN_BUS, SubaruMsg.Brake_Pedal)
    self._rx(car_msg)

    return fwd_bus == SUBARU_CAM_BUS

  def test_alt_bus(self):
    self._rx(self._car_msg())
    self.safety.set_controls_allowed(True)

    self._rx(self.packer.make_can_msg_panda("Brake_Pedal", SUBARU_ALT_BUS, {"Brake_Pedal": 1, "COUNTER": 5}))

    self.assertTrue(self._tx(self._copy_msg()))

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
    checked_bits = {*range(8, 12), *range(16, 28), 34, *range(36, 48)}  # COUNTER, Speed, Brake_Lights, Brake_Pedal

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

  def test_new_drive(self):
    self._rx(self._car_msg(Brake_Pedal=1))
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._copy_msg(Brake_Pedal=1)))

    self._reset_safety_hooks()
    self.safety.set_controls_allowed(True)

    # each keeps one of the last drive's values
    for values in ({"Brake_Pedal": 0}, {"Brake_Pedal": 1, "COUNTER": 0}):
      self.assertFalse(self._tx(self._copy_msg(**values)), values)

    self.assertTrue(self._forwards(self._car_msg()))

  def test_other_cars(self):
    gen2_angle = Panda.FLAG_SUBARU_GEN2 | Panda.FLAG_SUBARU_LKAS_ANGLE

    for flags in (0, Panda.FLAG_SUBARU_GEN2, Panda.FLAG_SUBARU_GEN2 | Panda.FLAG_SUBARU_SNG, gen2_angle, gen2_angle | Panda.FLAG_SUBARU_SNG,
                  Panda.FLAG_SUBARU_LONG, Panda.FLAG_SUBARU_LONG | Panda.FLAG_SUBARU_SNG):
      self.safety.set_safety_hooks(Panda.SAFETY_SUBARU, flags)
      self._rx(self._car_msg())
      self.safety.set_controls_allowed(True)

      self.assertFalse(self._tx(self._copy_msg()), flags)
      self.assertTrue(self._forwards(self._car_msg()), flags)

  def test_refused_copy(self):
    self._rx(self._car_msg())
    self.safety.set_controls_allowed(True)

    short_copy = self._copy_msg()
    short_copy[0].data_len_code = 7

    for case, copy in (("speed", self._copy_msg(Speed=0)), ("bus", self._copy_msg(bus=SUBARU_MAIN_BUS)), ("length", short_copy)):
      self.assertFalse(self._tx(copy), case)
      self.assertEqual(SUBARU_CAM_BUS, self.safety.safety_fwd_hook(SUBARU_MAIN_BUS, SubaruMsg.Brake_Pedal), case)

    # the one that went out before it still takes its turn
    self.assertTrue(self._tx(self._copy_msg()))
    self.assertFalse(self._tx(self._copy_msg(Speed=0)))
    self.assertFalse(self._forwards(self._car_msg()))

  def test_required_messages(self):
    self._check_required_msgs([self._car_msg(), self._pcm_status_msg(False), self._speed_msg(0), self._torque_driver_msg(0),
                               self._user_brake_msg(False), self._user_gas_msg(0)])

  def test_rx_checks(self):
    self.assertIn(((SubaruMsg.Brake_Pedal, SUBARU_MAIN_BUS, 8, True, 15, False, 50),), common.safety_config_lists(self.safety)[0])


class TestSubaruGen1RaisedTorqueSNGSafety(TestSubaruGen1RaisedTorqueSafety, TestSubaruGen1SNGSafety):
  FLAGS = Panda.FLAG_SUBARU_RAISED_TORQUE | Panda.FLAG_SUBARU_SNG


class TestSubaruGen2AngleRaisedTorqueSafety(TestSubaruGen2AngleStockLongitudinalSafety):
  FLAGS = Panda.FLAG_SUBARU_GEN2 | Panda.FLAG_SUBARU_LKAS_ANGLE | Panda.FLAG_SUBARU_RAISED_TORQUE


class TestSubaruGen2RaisedTorqueSafety(TestSubaruGen2TorqueStockLongitudinalSafety):
  MAX_RATE_DOWN = 50
  MAX_RATE_UP = 35

  MAX_TORQUE = 1500

  FLAGS = Panda.FLAG_SUBARU_GEN2 | Panda.FLAG_SUBARU_RAISED_TORQUE


if __name__ == "__main__":
  unittest.main()
