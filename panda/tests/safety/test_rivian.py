#!/usr/bin/env python3
import unittest
from openpilot.selfdrive.car.rivian.values import RivianSafetyFlags
from panda import Panda
from panda.tests.libpanda import libpanda_py
import panda.tests.safety.common as common
from panda.tests.safety.common import CANPackerPanda


class TestRivianSafetyBase(common.PandaCarSafetyTest, common.DriverTorqueSteeringSafetyTest, common.LongitudinalAccelSafetyTest,
                           common.SpeedMismatchSafetyTest):

  TX_MSGS = [[0x120, 0], [0x321, 2], [0x162, 2]]
  STANDSTILL_THRESHOLD = 0
  RELAY_MALFUNCTION_ADDRS = {0: (0x120,), 2: (0x321, 0x162)}
  FWD_BLACKLISTED_ADDRS = {0: [0x321, 0x162], 2: [0x120]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  MAX_TORQUE = 350
  MAX_TORQUE_LOOKUP = [9, 17], [350, 250]
  DYNAMIC_MAX_TORQUE = True
  MAX_RATE_UP = 3
  MAX_RATE_DOWN = 5

  MAX_RT_DELTA = 125
  RT_INTERVAL = 250000

  DRIVER_TORQUE_ALLOWANCE = 100
  DRIVER_TORQUE_FACTOR = 2

  SAFETY_PARAM = 0

  cnt_speed = 0
  cnt_speed_2 = 0
  cnt_torque = 0
  cnt_brake = 0
  cnt_pcm = 0

  @classmethod
  def setUpClass(cls):
    if cls.__name__ == "TestRivianSafetyBase":
      cls.packer = None
      cls.safety = None
      raise unittest.SkipTest

  def setUp(self):
    self.packer = CANPackerPanda("rivian_primary_actuator")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_RIVIAN, self.SAFETY_PARAM)
    self.safety.init_tests()

  def _torque_driver_msg(self, torque):
    values = {"EPAS_TorsionBarTorque": torque / 100.0, "EPAS_SystemStatus_Counter": self.cnt_torque % 15}
    self.__class__.cnt_torque += 1
    return self.packer.make_can_msg_panda("EPAS_SystemStatus", 0, values)

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"ACM_lkaStrToqReq": torque, "ACM_lkaActToi": steer_req}
    return self.packer.make_can_msg_panda("ACM_lkaHbaCmd", 0, values)

  def _speed_msg(self, speed, quality_flag=True):
    values = {"ESP_Vehicle_Speed": speed * 3.6, "ESP_Status_Counter": self.cnt_speed % 15, "ESP_Vehicle_Speed_Q": quality_flag}
    self.__class__.cnt_speed += 1
    return self.packer.make_can_msg_panda("ESP_Status", 0, values)

  def _speed_msg_2(self, speed, quality_flag=True):
    # Rivian has a dynamic max torque limit based on speed, so it checks two sources
    return self._user_gas_msg(0, speed, quality_flag)

  def _user_brake_msg(self, brake, quality_flag=True):
    values = {"iBESP2_BrakePedalApplied": brake, "iBESP2_BrakePedalApplied_Q": quality_flag,
              "iBESP2_AliveCounter": self.cnt_brake % 15}
    self.__class__.cnt_brake += 1
    return self.packer.make_can_msg_panda("iBESP2", 0, values)

  def _user_gas_msg(self, gas, speed=0, quality_flag=True):
    values = {"VDM_AcceleratorPedalPosition": gas, "VDM_VehicleSpeed": speed * 3.6,
              "VDM_PropStatus_Counter": self.cnt_speed_2 % 15, "VDM_VehicleSpeedQ": quality_flag}
    self.__class__.cnt_speed_2 += 1
    return self.packer.make_can_msg_panda("VDM_PropStatus", 0, values)

  def _pcm_status_msg(self, enable):
    values = {"ACM_FeatureStatus": enable, "ACM_Unkown1": 1, "ACM_Status_Counter": self.cnt_pcm % 15}
    self.__class__.cnt_pcm += 1
    return self.packer.make_can_msg_panda("ACM_Status", 2, values)

  def _accel_msg(self, accel: float):
    values = {"ACM_AccelerationRequest": accel}
    return self.packer.make_can_msg_panda("ACM_longitudinalRequest", 0, values)

  def test_adas_status(self):
    # For canceling stock ACC
    for controls_allowed in (True, False):
      self.safety.set_controls_allowed(controls_allowed)
      for interface_status in range(4):
        values = {"VDM_AdasInterfaceStatus": interface_status}
        self.assertTrue(self._tx(self.packer.make_can_msg_panda("VDM_AdasSts", 2, values)))

  def test_cruise_features(self):
    # only ACC lets openpilot take over, not the car's own steering or a fault
    for feature_status in range(8):
      self._rx(self._pcm_status_msg(0))
      self._rx(self._pcm_status_msg(feature_status))
      self.assertEqual(feature_status == 1, self.safety.get_controls_allowed())

  def test_light_gas(self):
    # the pedal's two lowest bits are in another byte
    for gas in (0.1, 0.2, 0.3):
      self._rx(self._user_gas_msg(0))
      self.safety.set_controls_allowed(True)
      self._rx(self._user_gas_msg(gas))
      self.assertFalse(self.safety.get_controls_allowed())

  def test_max_torque_lowest_speed(self):
    self._reset_speed_measurement(40)
    self._rx(self._speed_msg(9))
    self.safety.set_controls_allowed(True)
    self._set_prev_torque(self.MAX_TORQUE)

    self.assertTrue(self._tx(self._torque_cmd_msg(self.MAX_TORQUE)))

  def test_rx_hook(self):
    msgs = {
      "brake": lambda: self._user_brake_msg(0),
      "cruise": lambda: self._pcm_status_msg(True),
      "driver torque": lambda: self._torque_driver_msg(0),
      "gas": lambda: self._user_gas_msg(0),
      "speed": lambda: self._speed_msg(0),
    }
    for name, msg in msgs.items():
      # one lap of the counter and past its wrap
      for _ in range(common.MAX_WRONG_COUNTERS + 16):
        self.safety.set_controls_allowed(True)
        self.assertTrue(self._rx(msg()), name)
        self.assertTrue(self.safety.get_controls_allowed(), name)

      # a changed byte fails the checksum
      for byte in range(5):
        to_push = msg()
        to_push[0].data[byte] ^= 0x10
        self.safety.set_controls_allowed(True)
        self.assertFalse(self._rx(to_push), (name, byte))
        self.assertFalse(self.safety.get_controls_allowed(), (name, byte))

      # a repeated counter is let through until there are too many
      for _ in range(common.MAX_WRONG_COUNTERS + 1):
        self.assertTrue(self._rx(msg()), name)
      repeated = msg()
      for i in range(common.MAX_WRONG_COUNTERS):
        self.safety.set_controls_allowed(True)
        self.assertTrue(self._rx(repeated), (name, i))
      self.assertFalse(self._rx(repeated), name)
      self.assertFalse(self.safety.get_controls_allowed(), name)

  def test_rx_hook_quality_flags(self):
    for msg in (self._speed_msg, self._speed_msg_2, self._user_brake_msg):
      # 0 is not ready or off, 1 is normal, and 2 is a fault
      for quality_flag in range(4):
        self.safety.set_controls_allowed(True)
        self.assertEqual(quality_flag == 1, self._rx(msg(0, quality_flag=quality_flag)))
        self.assertEqual(quality_flag == 1, self.safety.get_controls_allowed())

  def test_vehicle_speed_measurements(self):
    self._common_measurement_test(self._speed_msg, 0, 80, common.VEHICLE_SPEED_FACTOR,
                                  self.safety.get_vehicle_speed_min, self.safety.get_vehicle_speed_max)

  def test_wheel_touch(self):
    # For hiding hold wheel alert on engage
    for controls_allowed in (True, False):
      self.safety.set_controls_allowed(controls_allowed)
      values = {
        "SCCM_WheelTouch_HandsOn": 1 if controls_allowed else 0,
        "SCCM_WheelTouch_CapacitiveValue": 100 if controls_allowed else 0,
        "SCCM_WheelTouch_Calibration": 100,
      }
      self.assertTrue(self._tx(self.packer.make_can_msg_panda("SCCM_WheelTouch", 2, values)))


class TestRivianStockSafety(TestRivianSafetyBase):

  def test_accel_actuation_limits(self, stock_longitudinal=True):
    super().test_accel_actuation_limits(stock_longitudinal=stock_longitudinal)


class TestRivianLongitudinalSafety(TestRivianSafetyBase):

  TX_MSGS = [[0x120, 0], [0x321, 2], [0x162, 2], [0x160, 0]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x120, 0x160), 2: (0x321, 0x162)}
  FWD_BLACKLISTED_ADDRS = {0: [0x321, 0x162], 2: [0x120, 0x160]}

  SAFETY_PARAM = RivianSafetyFlags.LONG_CONTROL


class TestRivianIgnition(unittest.TestCase):
  DRIVE_ON = 1
  POWER_MODES = range(4)

  def setUp(self):
    self.packer = CANPackerPanda("rivian_primary_actuator")
    self.safety = libpanda_py.libpanda

  def _ignition_msg(self, power_mode, counter, bus=0):
    values = {"VDM_EpasPowerMode": power_mode, "VDM_OutputSigs_Counter": counter % 15}
    return self.packer.make_can_msg_panda("VDM_OutputSignals", bus, values)

  def _check_ignition(self, msg, read, ignition):
    # each message read resets the panda's ignition timeout
    self.safety.set_ignition_can_cnt(2)
    self.safety.ignition_can_hook(msg)
    self.assertEqual(0 if read else 2, self.safety.get_ignition_can_cnt())
    self.assertEqual(ignition, self.safety.get_ignition_can())

  def _start_with(self, power_mode, counter=14):
    for i in (counter - 1, counter):
      self.safety.ignition_can_hook(self._ignition_msg(power_mode, i))
    self.assertEqual(power_mode == self.DRIVE_ON, self.safety.get_ignition_can())

  def test_ignition(self):
    for start in self.POWER_MODES:
      for power_mode in self.POWER_MODES:
        self._start_with(start)
        self._check_ignition(self._ignition_msg(power_mode, 0), True, power_mode == self.DRIVE_ON)

  def test_ignition_counter(self):
    for counter in range(1, 16):
      self._start_with(self.DRIVE_ON, counter)

      # a repeated and a skipped counter
      self._check_ignition(self._ignition_msg(0, counter), False, True)
      self._check_ignition(self._ignition_msg(0, counter + 2), False, True)
      self._check_ignition(self._ignition_msg(0, counter + 3), True, False)

  def test_other_messages_ignored(self):
    self._start_with(self.DRIVE_ON)

    # another bus and another length
    for bus in (1, 2):
      self._check_ignition(self._ignition_msg(0, 0, bus), False, True)
    self._check_ignition(common.make_msg(0, 0x152, 7), False, True)

    # an older Subaru's high beam sits on the same bit
    packer = CANPackerPanda("subaru_outback_2015_generated")
    self._start_with(0, 4)
    for counter in range(32):
      self._check_ignition(packer.make_can_msg_panda("Stalk", 0, {"COUNTER": counter % 16, "Highbeam": 1}), False, False)


if __name__ == "__main__":
  unittest.main()
