#!/usr/bin/env python3
import unittest

from openpilot.selfdrive.car.lateral import AngleSteeringLimitsVM, get_max_angle_delta_vm, get_max_angle_vm
from openpilot.selfdrive.car.psa.carcontroller import get_safety_CP
from openpilot.selfdrive.car.psa.values import CarControllerParams
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel
from panda import Panda
from panda.tests.libpanda import libpanda_py
import panda.tests.safety.common as common
from panda.tests.safety.common import CANPackerPanda, MAX_WRONG_COUNTERS

LANE_KEEP_ASSIST = 0x3F2

# the safety limits with the speed it measured, less this
ANGLE_SPEED_FUDGE = 0.99  # m/s


class SafetyLimits(CarControllerParams):
  ANGLE_LIMITS = AngleSteeringLimitsVM(390)  # safety uses the ISO limits


class TestPsaSafety(common.PandaCarSafetyTest, common.AngleSteeringSafetyTest):

  STANDSTILL_THRESHOLD = 0

  RELAY_MALFUNCTION_ADDRS = {0: (LANE_KEEP_ASSIST,)}
  FWD_BLACKLISTED_ADDRS = {2: [LANE_KEEP_ASSIST]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}
  TX_MSGS = [[LANE_KEEP_ASSIST, 0]]

  STEER_ANGLE_MAX = 390  # deg
  DEG_TO_CAN = 10

  LATERAL_FREQUENCY = 20  # Hz

  # the messages the safety needs, with the bus of each
  RX_MSGS = {
    "DRIVER": 2,
    "Dat_BSI": 2,
    "HS2_DAT_MDD_CMD_452": 1,
    "HS2_DYN_ABR_38D": 0,
    "STEERING": 0,
    "STEERING_ALT": 2,
  }

  # the ones with a counter and a checksum it reads
  RX_CHECKED_MSGS = ("HS2_DAT_MDD_CMD_452", "HS2_DYN_ABR_38D")

  cnt_angle_cmd = 0

  def setUp(self):
    self.packer = CANPackerPanda("psa_aee2010_r3")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_PSA, 0)
    self.safety.init_tests()
    self.VM = VehicleModel(get_safety_CP())

  def _get_steer_cmd_angle_max(self, speed):
    return get_max_angle_vm(max(speed, 1), self.VM, SafetyLimits)

  def _reset_fudged_speed(self, speed):
    self._reset_speed_measurement(speed)
    return max(speed - ANGLE_SPEED_FUDGE, 1)

  def _rx_check_msg(self, name, values=None):
    return self.packer.make_can_msg_panda(name, self.RX_MSGS[name], values or {})

  def _angle_cmd_msg(self, angle: float, enabled: bool, increment_timer: bool = True):
    if increment_timer:
      self.safety.set_timer(self.cnt_angle_cmd * int(1e6 / self.LATERAL_FREQUENCY))
      self.__class__.cnt_angle_cmd += 1
    values = {"SET_ANGLE": angle, "TORQUE_FACTOR": 100 if enabled else 0}
    return self.packer.make_can_msg_panda("LANE_KEEP_ASSIST", 0, values)

  def _angle_meas_msg(self, angle: float):
    return self._rx_check_msg("STEERING_ALT", {"ANGLE": angle})

  def _pcm_status_msg(self, enable):
    return self._rx_check_msg("HS2_DAT_MDD_CMD_452", {"RVV_ACC_ACTIVATION_REQ": enable})

  def _speed_msg(self, speed):
    return self._rx_check_msg("HS2_DYN_ABR_38D", {"VITESSE_VEHICULE_ROUES": speed * 3.6})

  def _user_brake_msg(self, brake):
    return self._rx_check_msg("Dat_BSI", {"P013_MainBrake": brake})

  def _user_gas_msg(self, gas):
    return self._rx_check_msg("DRIVER", {"GAS_PEDAL": int(gas * 100)})

  def test_required_messages(self):
    msgs = [self._rx_check_msg(name) for name in self.RX_MSGS if name != "DRIVER"]
    for length in (6, 7):  # the gas pedal's length varies by car
      self._check_required_msgs([*msgs, common.make_msg(2, 0x56E, length)])

  def test_gas_msg_lengths(self):
    for length in (6, 7):
      self._reset_safety_hooks()
      for gas in (1, 0):
        self.assertTrue(self._rx(common.make_msg(2, 0x56E, dat=bytes([0, 0, 0, gas]).ljust(length, b"\x00"))))
        self.assertEqual(gas, self.safety.get_gas_pressed_prev())

  def test_vehicle_moving_bits(self):
    for bit in range(16):
      self._rx(self._speed_msg(0))
      self.assertFalse(self.safety.get_vehicle_moving(), bit)
      self._rx(self._speed_msg(2 ** bit * 0.01 / 3.6))
      self.assertTrue(self.safety.get_vehicle_moving(), bit)

  def test_other_buses_ignored(self):
    self.safety.set_controls_allowed(True)
    for name, values in (("DRIVER", {"GAS_PEDAL": 50}), ("Dat_BSI", {"P013_MainBrake": 1}), ("HS2_DAT_MDD_CMD_452", {}),
                         ("HS2_DYN_ABR_38D", {"VITESSE_VEHICULE_ROUES": 50}), ("STEERING_ALT", {"ANGLE": 50})):
      for bus in {0, 1, 2} - {self.RX_MSGS[name]}:
        self._rx(self.packer.make_can_msg_panda(name, bus, values))

    self.assertTrue(self.safety.get_controls_allowed())
    self.assertFalse(self.safety.get_vehicle_moving())
    self.assertEqual(0, self.safety.get_angle_meas_max())

  def test_rx_checksum(self):
    for name in self.RX_CHECKED_MSGS:
      for bit in range(self._rx_check_msg(name)[0].data_len_code * 8):
        self._reset_safety_hooks()
        msg = self._rx_check_msg(name)
        self.assertTrue(self._rx(msg), name)

        self.safety.set_controls_allowed(True)
        msg[0].data[bit // 8] ^= 1 << (bit % 8)
        self.assertFalse(self._rx(msg), (name, bit))
        self.assertFalse(self.safety.get_controls_allowed())

  def test_rx_counter(self):
    # Replayed counters fail RX from the MAX_WRONG_COUNTERS'th on, and valid frames recover
    for name in self.RX_CHECKED_MSGS:
      self._reset_safety_hooks()
      for i in range(20):
        msg = self._rx_check_msg(name)
        self.assertTrue(self._rx(msg), (name, i))

      for i in range(1, MAX_WRONG_COUNTERS + 1):
        self.safety.set_controls_allowed(True)
        self.assertEqual(i < MAX_WRONG_COUNTERS, self._rx(msg), (name, i))
      self.assertFalse(self.safety.get_controls_allowed())

      self.assertTrue(self._rx(self._rx_check_msg(name)), name)

  def test_rx_quality_flag(self):
    # VITESSE_VEHICULE_ROUES == 0xFFFF is Invalid
    for raw in (0, 1, 0x00FF, 0xFF00, 0xFEFF, 0xFFFE, 0xFFFF):
      self.assertEqual(raw != 0xFFFF, self._rx(self._rx_check_msg("HS2_DYN_ABR_38D", {"VITESSE_VEHICULE_ROUES": raw * 0.01})), hex(raw))

  def test_angle_cmd_when_enabled(self):
    # lateral accel and jerk limits, safety allows one CAN unit of tolerance
    for speed in range(1, 41):
      speed = self._reset_fudged_speed(speed)
      max_angle = int(get_max_angle_vm(speed, self.VM, SafetyLimits) * self.DEG_TO_CAN + 1)
      max_delta = int(get_max_angle_delta_vm(speed, self.VM, SafetyLimits) * self.DEG_TO_CAN + 1)

      for last, limit in ((max_angle, max_angle), (0, max_delta)):
        if limit >= self.STEER_ANGLE_MAX * self.DEG_TO_CAN:
          continue
        for sign in (-1, 1):
          for over in (0, 1):
            self.safety.set_controls_allowed(True)
            self.safety.set_desired_angle_last(sign * last)
            self.assertEqual(not over, self._tx(self._angle_cmd_msg(sign * (limit + over) / self.DEG_TO_CAN, True)))

  def test_first_angle_cmd(self):
    # the first command is limited from the last measurement, not from the last angle openpilot sent while off
    for speed in (5, 15, 25):
      speed = self._reset_fudged_speed(speed)
      max_delta = int(get_max_angle_delta_vm(speed, self.VM, SafetyLimits) * self.DEG_TO_CAN + 1)
      for over in (0, 1):
        self._reset_angle_measurement(10)
        self._rx(self._angle_meas_msg(11))

        self.safety.set_controls_allowed(False)
        self.assertTrue(self._tx(self._angle_cmd_msg(10, False)))

        self.safety.set_controls_allowed(True)
        self.assertEqual(not over, self._tx(self._angle_cmd_msg(11 - (max_delta + over) / self.DEG_TO_CAN, True)))

  def test_max_inactive_angle(self):
    # a wheel turned past STEER_ANGLE_MAX is met with the largest angle openpilot sends
    for sign in (-1, 1):
      self._reset_angle_measurement(400 * sign)
      self.assertTrue(self._tx(self._angle_cmd_msg(self.STEER_ANGLE_MAX * sign, False)))
      self.assertFalse(self._tx(self._angle_cmd_msg(400 * sign, False)))

  def test_torque_factor(self):
    self.safety.set_controls_allowed(False)
    for torque_factor in range(101):
      msg = self.packer.make_can_msg_panda("LANE_KEEP_ASSIST", 0, {"TORQUE_FACTOR": torque_factor})
      self.assertEqual(torque_factor == 0, self._tx(msg))


class TestPsaIgnition(unittest.TestCase):
  BUSES = (0, 2)  # the BSI is on bus 2 and only reaches bus 0 while the relay is open

  def setUp(self):
    self.safety = libpanda_py.libpanda

  def _ignition_msg(self, value, counter, bus, length=8):
    # IS_DAT_BSI_432->ETAT_PRINCIP_SEV 0=stop, 1=ignition on, 2=cranking
    return common.make_msg(bus, 0x432, dat=bytes([0, counter % 16, 0, 0, 0, 0, value, 0])[:length])

  def _check_ignition(self, msg, read, ignition):
    # each message read resets the panda's ignition timeout
    self.safety.set_ignition_can_cnt(2)
    self.safety.ignition_can_hook(msg)
    self.assertEqual(0 if read else 2, self.safety.get_ignition_can_cnt())
    self.assertEqual(ignition, self.safety.get_ignition_can())

  def _start_with(self, value, bus, counter=15):
    for i in (counter - 1, counter):
      self.safety.ignition_can_hook(self._ignition_msg(value, i, bus))
    self.assertEqual(value != 0, self.safety.get_ignition_can())

  def test_ignition(self):
    for bus in self.BUSES:
      for start in (0, 1):
        for value in range(4):
          self._start_with(start, bus)
          self._check_ignition(self._ignition_msg(value, 0, bus), True, value != 0)

  def test_ignition_counter(self):
    for bus in self.BUSES:
      for counter in range(16):
        self._start_with(1, bus, counter)

        # a repeated and a skipped counter
        self._check_ignition(self._ignition_msg(0, counter, bus), False, True)
        self._check_ignition(self._ignition_msg(0, counter + 2, bus), False, True)
        self._check_ignition(self._ignition_msg(0, counter + 3, bus), True, False)

  def test_other_messages_ignored(self):
    # each bus keeps its own counter
    for bus, counter in ((0, 15), (2, 7)):
      self._start_with(1, bus, counter)
    self._check_ignition(self._ignition_msg(0, 8, 0), False, True)

    # another bus and another length
    for counter in range(16):
      self._check_ignition(self._ignition_msg(0, counter, 1), False, True)
      for bus in self.BUSES:
        self._check_ignition(self._ignition_msg(0, counter, bus, 7), False, True)


if __name__ == "__main__":
  unittest.main()
