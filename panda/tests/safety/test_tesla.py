#!/usr/bin/env python3
import unittest
import numpy as np

from opendbc.can.can_define import CANDefine
from openpilot.common.conversions import Conversions as CV
from openpilot.selfdrive.car.lateral import get_max_angle_delta_vm, get_max_angle_vm
from openpilot.selfdrive.car.tesla.carcontroller import get_safety_CP
from openpilot.selfdrive.car.tesla.values import CarControllerParams
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel
from panda import Panda
from panda.tests.libpanda import libpanda_py
import panda.tests.safety.common as common
from panda.tests.safety.common import CANPackerPanda, MAX_WRONG_COUNTERS, VEHICLE_SPEED_FACTOR, away_round, round_speed, speeds_within_delta

MSG_DAS_steeringControl = 0x488
MSG_APS_eacMonitor = 0x27d
MSG_DAS_Control = 0x2b9

# the safety limits with the speed it measured, less this
ANGLE_SPEED_FUDGE = 0.99  # m/s


def round_angle(apply_angle, can_offset=0):
  apply_angle_can = (apply_angle + 1638.35) / 0.1 + can_offset
  # 0.49999_ == 0.5
  rnd_offset = 1e-5 if apply_angle >= 0 else -1e-5
  return away_round(apply_angle_can + rnd_offset) * 0.1 - 1638.35


TESLA_DBC = "tesla_model3_party"
TESLA_HW1_DBC = "tesla_can"


class TestTeslaSafetyBase(common.PandaCarSafetyTest, common.AngleSteeringSafetyTest, common.LongitudinalAccelSafetyTest):

  LONGITUDINAL = True
  SAFETY_PARAM = 0

  RELAY_MALFUNCTION_ADDRS = {0: (MSG_DAS_steeringControl, MSG_APS_eacMonitor)}
  FWD_BLACKLISTED_ADDRS = {2: [MSG_DAS_steeringControl, MSG_APS_eacMonitor]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}
  TX_MSGS = [[MSG_DAS_steeringControl, 0], [MSG_APS_eacMonitor, 0], [MSG_DAS_Control, 0]]

  STANDSTILL_THRESHOLD = 0.1

  # the camera's message that is only forwarded while Autopark/Summon is active
  AUTOPARK_FWD_ADDR = MSG_APS_eacMonitor

  # the cars whose DAS_steeringControlType has another size
  OTHER_STEER_TYPE_DBC = TESLA_HW1_DBC

  # Angle control limits
  STEER_ANGLE_MAX = 360  # deg
  DEG_TO_CAN = 10

  # Real time limits
  LATERAL_FREQUENCY = 50  # Hz

  # Long control limits
  MAX_ACCEL = 2.0
  MIN_ACCEL = -3.48
  INACTIVE_ACCEL = 0.0

  cnt_angle_cmd = 0

  @staticmethod
  def _can_speed(speed):
    # match DI_vehicleSpeed rounding on CAN
    return away_round(speed / 0.08 * 3.6) * 0.08 / 3.6

  @staticmethod
  def _can_speed_2(speed):
    # match ESP_vehicleSpeed rounding on CAN
    return away_round(speed * 2 * 3.6) / 2 / 3.6

  def _get_steer_cmd_angle_max(self, speed):
    return get_max_angle_vm(max(speed, 1), self.VM, CarControllerParams)

  # the messages the safety needs, with the bus of each
  RX_MSGS = {
    "DAS_control": 2,
    "DAS_steeringControl": 2,
    "DI_speed": 0,
    "DI_state": 0,
    "DI_systemStatus": 0,
    "EPAS3S_sysStatus": 0,
    "ESP_B": 0,
    "ESP_status": 0,
    "UI_warning": 0,
  }

  RX_BITS_WITHOUT_CHECKSUM: dict[str, tuple[int, ...]] = {}

  @classmethod
  def setUpClass(cls):
    if cls.__name__.endswith('Base'):
      cls.safety = None
      raise unittest.SkipTest

  def setUp(self):
    self.packer = CANPackerPanda(TESLA_DBC)
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_TESLA, self.SAFETY_PARAM)
    self.safety.init_tests()
    self.VM = VehicleModel(get_safety_CP())
    self.define = CANDefine(TESLA_DBC)
    self.acc_states = {d: v for v, d in self.define.dv["DAS_control"]["DAS_accState"].items()}
    self.autopark_states = {d: v for v, d in self.define.dv["DI_state"]["DI_autoparkState"].items()}
    self.active_autopark_states = [self.autopark_states[s] for s in ('ACTIVE', 'COMPLETE', 'SELFPARK_STARTED')]

    self.steer_control_types = {d: v for v, d in self.define.dv["DAS_steeringControl"]["DAS_steeringControlType"].items()}

  def _angle_cmd_msg(self, angle: float, state: bool | int, increment_timer: bool = True, bus: int = 0):
    values = {"DAS_steeringAngleRequest": angle, "DAS_steeringControlType": int(state)}
    if increment_timer:
      self.safety.set_timer(self.cnt_angle_cmd * int(1e6 / self.LATERAL_FREQUENCY))
      self.__class__.cnt_angle_cmd += 1
    return self.packer.make_can_msg_panda("DAS_steeringControl", bus, values)

  def _angle_meas_msg(self, angle: float, hands_on_level: int = 0, eac_status: int = 1, eac_error_code: int = 0):
    values = {"EPAS3S_internalSAS": angle, "EPAS3S_handsOnLevel": hands_on_level,
              "EPAS3S_eacStatus": eac_status, "EPAS3S_eacErrorCode": eac_error_code}
    return self.packer.make_can_msg_panda("EPAS3S_sysStatus", 0, values)

  def _user_brake_msg(self, brake):
    values = {"ESP_driverBrakeApply": 2 if brake else 1}
    return self.packer.make_can_msg_panda("ESP_status", 0, values)

  # ESP_driverBrakeApply 0 is NotInit_orOff, 3 is Faulty_SNA
  RX_QUALITY_FLAGS = {
    "ESP_B": {"ESP_wheelSpeedsQF": (1,)},
    "ESP_status": {"ESP_driverBrakeApply": (1, 2)},
  }

  def _rx_check_msg(self, name, values=None):
    quality_flags = {sig: valid[0] for sig, valid in self.RX_QUALITY_FLAGS.get(name, {}).items()}
    return self.packer.make_can_msg_panda(name, self.RX_MSGS[name], {**quality_flags, **(values or {})})

  def _reset_fudged_speed(self, speed):
    speed = self._can_speed(speed + ANGLE_SPEED_FUDGE)
    self._reset_speed_measurement(speed)
    return max(round_speed(speed) - ANGLE_SPEED_FUDGE, 1)

  def _speed_msg(self, speed):
    values = {"DI_vehicleSpeed": speed * 3.6}
    return self.packer.make_can_msg_panda("DI_speed", 0, values)

  def _speed_msg_2(self, speed):
    values = {"ESP_vehicleSpeed": speed * 3.6, "ESP_wheelSpeedsQF": 1}
    return self.packer.make_can_msg_panda("ESP_B", 0, values)

  def _vehicle_moving_msg(self, speed: float):
    values = {"ESP_vehicleStandstillSts": 1 if speed <= self.STANDSTILL_THRESHOLD else 0, "ESP_wheelSpeedsQF": 1}
    return self.packer.make_can_msg_panda("ESP_B", 0, values)

  def _user_gas_msg(self, gas):
    values = {"DI_accelPedalPos": gas}
    return self.packer.make_can_msg_panda("DI_systemStatus", 0, values)

  def _pcm_status_msg(self, enable, autopark_state=0):
    values = {
      "DI_cruiseState": 2 if enable else 0,
      "DI_autoparkState": autopark_state,
    }
    return self.packer.make_can_msg_panda("DI_state", 0, values)

  def _long_control_msg(self, set_speed, acc_state=0, jerk_limits=(0, 0), accel_limits=(0, 0), aeb_event=0, bus=0):
    values = {
      "DAS_setSpeed": set_speed,
      "DAS_accState": acc_state,
      "DAS_aebEvent": aeb_event,
      "DAS_jerkMin": jerk_limits[0],
      "DAS_jerkMax": jerk_limits[1],
      "DAS_accelMin": accel_limits[0],
      "DAS_accelMax": accel_limits[1],
    }
    return self.packer.make_can_msg_panda("DAS_control", bus, values)

  def _accel_msg(self, accel: float):
    # For common.LongitudinalAccelSafetyTest
    return self._long_control_msg(10, accel_limits=(accel, max(accel, 0)))

  def test_vehicle_speed_measurements(self):
    # OVERRIDDEN: 79.1667 is the max speed in m/s
    self._common_measurement_test(self._speed_msg, 0, 285 / 3.6, VEHICLE_SPEED_FACTOR,
                                  self.safety.get_vehicle_speed_min, self.safety.get_vehicle_speed_max)

  def test_steering_angle_measurements(self, max_angle=STEER_ANGLE_MAX):
    super().test_steering_angle_measurements(max_angle)

  def test_required_messages(self):
    self._check_required_msgs([self._rx_check_msg(name) for name in self.RX_MSGS])

  def test_rx_checksum(self):
    for name in self.RX_MSGS:
      for bit in set(range(self._rx_check_msg(name)[0].data_len_code * 8)) - set(self.RX_BITS_WITHOUT_CHECKSUM.get(name, ())):
        self._reset_safety_hooks()
        msg = self._rx_check_msg(name)
        self.assertTrue(self._rx(msg), name)

        self.safety.set_controls_allowed(True)
        msg[0].data[bit // 8] ^= 1 << (bit % 8)
        self.assertFalse(self._rx(msg), (name, bit))
        self.assertFalse(self.safety.get_controls_allowed())

  def test_rx_counter(self):
    # Replayed counters fail RX from the MAX_WRONG_COUNTERS'th on, and valid frames recover
    for name in self.RX_MSGS.keys() - {"BrakeMessage"}:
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
    for name, flags in self.RX_QUALITY_FLAGS.items():
      for sig, valid in flags.items():
        for value in range(4 if name in ("BrakeMessage", "ESP_status") else 2):
          self.assertEqual(value in valid, self._rx(self._rx_check_msg(name, {sig: value})), (name, value))

  def test_rx_hook_speed_mismatch(self):
    # TODO: overridden because of custom rounding
    # Tesla relies on speed for lateral limits close to ISO 11270, so it checks two sources
    for speed in np.arange(0, 40, 0.5):
      # match signal rounding on CAN
      speed = self._can_speed(speed)
      for speed_delta in np.arange(-5, 5, 0.1):
        speed_2 = self._can_speed_2(max(speed + speed_delta, 0))

        # Set controls allowed in between rx since first message can reset it
        self.assertTrue(self._rx(self._speed_msg(speed)))
        self.safety.set_controls_allowed(True)
        self.assertTrue(self._rx(self._speed_msg_2(speed_2)))

        within_delta = speeds_within_delta(speed, speed_2)
        self.assertEqual(self.safety.get_controls_allowed(), within_delta)

  def test_steering_wheel_disengage(self):
    # Tesla disengages when the user forcibly overrides the locked-in angle steering control
    # Either when the hands on level is high, or if there is a high angle rate fault
    for hands_on_level in range(4):
      for eac_status in range(8):
        for eac_error_code in range(16):
          self.safety.set_controls_allowed(True)

          should_disengage = hands_on_level >= 3 or (eac_status == 0 and eac_error_code == 9)
          self.assertTrue(self._rx(self._angle_meas_msg(0, hands_on_level=hands_on_level, eac_status=eac_status,
                                                        eac_error_code=eac_error_code)))
          self.assertNotEqual(should_disengage, self.safety.get_controls_allowed())
          self.assertEqual(should_disengage, self.safety.get_steering_disengage_prev())

          # Should not recover
          self.assertTrue(self._rx(self._angle_meas_msg(0, hands_on_level=0, eac_status=1, eac_error_code=0)))
          self.assertNotEqual(should_disengage, self.safety.get_controls_allowed())
          self.assertFalse(self.safety.get_steering_disengage_prev())

  def test_cruise_states(self):
    for state in range(8):
      self._rx(self._pcm_status_msg(False))
      self._rx(self.packer.make_can_msg_panda("DI_state", 0, {"DI_cruiseState": state}))
      self.assertEqual(state in (2, 3, 4, 6, 7), self.safety.get_controls_allowed())

  def test_autopark_summon_while_enabled(self):
    # We should not respect Autopark that activates while controls are allowed
    self._rx(self._pcm_status_msg(True, 0))

    self._rx(self._pcm_status_msg(True, self.autopark_states["SELFPARK_STARTED"]))
    self.assertTrue(self.safety.get_controls_allowed())
    self.assertTrue(self._tx(self._angle_cmd_msg(0, True)))
    self.assertTrue(self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"])))

    # We should still not respect Autopark if we disengage cruise
    self._rx(self._pcm_status_msg(False, self.autopark_states["SELFPARK_STARTED"]))
    self.assertFalse(self.safety.get_controls_allowed())
    self.assertTrue(self._tx(self._angle_cmd_msg(0, False)))
    self.assertTrue(self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"])))

  def test_autopark_assumed_on_startup(self):
    # DI_state is slow, so until it arrives the car could be parking itself
    self._reset_safety_hooks()
    self.assertFalse(self._tx(self._angle_cmd_msg(0, False)))
    self.assertFalse(self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"])))
    self.assertEqual(0, self.safety.safety_fwd_hook(2, MSG_DAS_steeringControl))

    self._rx(self._pcm_status_msg(False, 0))
    self.assertTrue(self._tx(self._angle_cmd_msg(0, False)))
    self.assertTrue(self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"])))
    self.assertEqual(-1, self.safety.safety_fwd_hook(2, MSG_DAS_steeringControl))

  def test_autopark_summon_behavior(self):
    for autopark_state in range(16):
      self._rx(self._pcm_status_msg(False, 0))

      # We shouldn't allow controls if Autopark is an active state
      autopark_active = autopark_state in self.active_autopark_states
      self._rx(self._pcm_status_msg(False, autopark_state))
      self._rx(self._pcm_status_msg(True, autopark_state))
      self.assertNotEqual(autopark_active, self.safety.get_controls_allowed())

      # We should also start blocking all inactive/active openpilot msgs
      self.assertNotEqual(autopark_active, self._tx(self._angle_cmd_msg(0, False)))
      self.assertNotEqual(autopark_active, self._tx(self._angle_cmd_msg(0, True)))
      self.assertNotEqual(autopark_active, self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"])))
      self.assertNotEqual(autopark_active or not self.LONGITUDINAL, self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_ON"])))
      self.assertEqual(0 if autopark_active else -1, self.safety.safety_fwd_hook(2, self.AUTOPARK_FWD_ADDR))

      # Regain controls when Autopark disables
      self._rx(self._pcm_status_msg(True, 0))
      self.assertTrue(self.safety.get_controls_allowed())
      self.assertTrue(self._tx(self._angle_cmd_msg(0, False)))
      self.assertTrue(self._tx(self._angle_cmd_msg(0, True)))
      self.assertTrue(self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"])))
      self.assertEqual(self.LONGITUDINAL, self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_ON"])))

  def test_steering_control_type(self):
    # Only angle control is allowed (no LANE_KEEP_ASSIST, EMERGENCY_LANE_KEEP, or FSD)
    self.safety.set_controls_allowed(True)
    for steer_control_type in range(8):
      should_tx = steer_control_type in (self.steer_control_types["NONE"],
                                         self.steer_control_types["ANGLE_CONTROL"])
      self.assertEqual(should_tx, self._tx(self._angle_cmd_msg(0, state=steer_control_type)))

  def test_other_steer_type_size(self):
    # DAS_steeringControlType has 3 bits on Model 3/Y and 2 on HW1, so neither car's ANGLE_CONTROL may be sent to the other
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._angle_cmd_msg(0, True)))

    self.packer = CANPackerPanda(self.OTHER_STEER_TYPE_DBC)
    self.assertFalse(self._tx(self._angle_cmd_msg(0, True)))

  def test_stock_lkas_passthrough(self):
    # TODO: make these generic passthrough tests
    no_lkas_msg = self._angle_cmd_msg(0, state=False)
    no_lkas_msg_cam = self._angle_cmd_msg(0, state=True, bus=2)
    lkas_msg_cam = self._angle_cmd_msg(0, state=self.steer_control_types['LANE_KEEP_ASSIST'], bus=2)

    # stock system sends no LKAS -> no forwarding, and OP is allowed to TX
    self.assertEqual(1, self._rx(no_lkas_msg_cam))
    self.assertEqual(-1, self.safety.safety_fwd_hook(2, no_lkas_msg_cam[0].addr))
    self.assertTrue(self._tx(no_lkas_msg))

    # stock system sends LKAS -> forwarding, and OP is not allowed to TX
    self.assertEqual(1, self._rx(lkas_msg_cam))
    self.assertEqual(0, self.safety.safety_fwd_hook(2, lkas_msg_cam[0].addr))
    self.assertFalse(self._tx(no_lkas_msg))

  def test_stock_lkas_while_enabled(self):
    # LKAS that starts while engaged is blocked, and stays blocked once disengaged
    no_lkas_msg_cam = self._angle_cmd_msg(0, state=False, bus=2)
    lkas_msg_cam = self._angle_cmd_msg(0, state=self.steer_control_types['LANE_KEEP_ASSIST'], bus=2)

    self._rx(no_lkas_msg_cam)
    for controls_allowed in (True, False):
      self.safety.set_controls_allowed(controls_allowed)
      self._rx(lkas_msg_cam)
      self.assertEqual(-1, self.safety.safety_fwd_hook(2, MSG_DAS_steeringControl))
      self.assertTrue(self._tx(self._angle_cmd_msg(0, state=False)))

  # Tesla uses get_max_angle_delta_vm and get_max_angle_vm for real lateral accel and jerk limits
  # TODO: integrate this into AngleSteeringSafetyTest
  def test_angle_cmd_when_enabled(self, max_angle=STEER_ANGLE_MAX):
    # We properly test lateral acceleration and jerk below
    pass

  def test_first_angle_cmd(self):
    # the first command is limited from the last measurement, not from the last angle openpilot sent while off
    for speed in (5, 15, 25):
      speed = self._reset_fudged_speed(speed)
      for units, should_tx in ((0, True), (1, False)):
        self._reset_angle_measurement(10)
        self._rx(self._angle_meas_msg(11))

        self.safety.set_controls_allowed(False)
        self.assertTrue(self._tx(self._angle_cmd_msg(10, False)))

        self.safety.set_controls_allowed(True)
        max_angle_delta = round_angle(get_max_angle_delta_vm(speed, self.VM, CarControllerParams), units)
        self.assertEqual(should_tx, self._tx(self._angle_cmd_msg(11 - max_angle_delta, True)))

  def test_max_inactive_angle(self):
    # the EPS faults above STEER_ANGLE_MAX, so a wheel turned further is met with the largest angle it takes
    for sign in (-1, 1):
      self._reset_angle_measurement(400 * sign)
      self.assertTrue(self._tx(self._angle_cmd_msg(self.STEER_ANGLE_MAX * sign, False)))
      self.assertFalse(self._tx(self._angle_cmd_msg(400 * sign, False)))

  def test_lateral_accel_limit(self):
    for speed in np.linspace(0, 40, 100):
      speed = self._reset_fudged_speed(speed)
      for sign in (-1, 1):
        self.safety.set_controls_allowed(True)

        # angle signal can't represent 0, so it biases one unit down
        angle_unit_offset = -1 if sign == -1 else 0

        # at limit (safety tolerance adds 1)
        max_angle = round_angle(get_max_angle_vm(speed, self.VM, CarControllerParams), angle_unit_offset + 1) * sign
        max_angle = np.clip(max_angle, -self.STEER_ANGLE_MAX, self.STEER_ANGLE_MAX)
        self.safety.set_desired_angle_last(round(max_angle * self.DEG_TO_CAN))

        self.assertTrue(self._tx(self._angle_cmd_msg(max_angle, True)))

        # 1 unit above limit
        max_angle_raw = round_angle(get_max_angle_vm(speed, self.VM, CarControllerParams), angle_unit_offset + 2) * sign
        max_angle = np.clip(max_angle_raw, -self.STEER_ANGLE_MAX, self.STEER_ANGLE_MAX)
        self._tx(self._angle_cmd_msg(max_angle, True))

        # at low speeds max angle is above 360, so adding 1 has no effect
        should_tx = abs(max_angle_raw) >= self.STEER_ANGLE_MAX
        self.assertEqual(should_tx, self._tx(self._angle_cmd_msg(max_angle, True)))

  def test_lateral_jerk_limit(self):
    for speed in np.linspace(0, 40, 100):
      speed = self._reset_fudged_speed(speed)
      for sign in (-1, 1):
        self.safety.set_controls_allowed(True)
        self._tx(self._angle_cmd_msg(0, True))

        # angle signal can't represent 0, so it biases one unit down
        angle_unit_offset = 1 if sign == -1 else 0

        # Stay within limits
        # Up
        max_angle_delta = round_angle(get_max_angle_delta_vm(speed, self.VM, CarControllerParams), angle_unit_offset) * sign
        self.assertTrue(self._tx(self._angle_cmd_msg(max_angle_delta, True)))

        # Don't change
        self.assertTrue(self._tx(self._angle_cmd_msg(max_angle_delta, True)))

        # Down
        self.assertTrue(self._tx(self._angle_cmd_msg(0, True)))

        # Inject too high rates
        # Up
        max_angle_delta = round_angle(get_max_angle_delta_vm(speed, self.VM, CarControllerParams), angle_unit_offset + 1) * sign
        self.assertFalse(self._tx(self._angle_cmd_msg(max_angle_delta, True)))

        # Don't change
        self.safety.set_desired_angle_last(round(max_angle_delta * self.DEG_TO_CAN))
        self.assertTrue(self._tx(self._angle_cmd_msg(max_angle_delta, True)))

        # Down
        self.assertFalse(self._tx(self._angle_cmd_msg(0, True)))

        # Recover
        self.assertTrue(self._tx(self._angle_cmd_msg(0, True)))


class TestTeslaStockSafety(TestTeslaSafetyBase):

  LONGITUDINAL = False

  def test_accel_actuation_limits(self, stock_longitudinal=True):
    super().test_accel_actuation_limits(stock_longitudinal=stock_longitudinal)

  def test_cancel(self):
    for acc_state in range(16):
      self.safety.set_controls_allowed(True)
      should_tx = acc_state == self.acc_states["ACC_CANCEL_GENERIC_SILENT"]
      self.assertFalse(self._tx(self._long_control_msg(0, acc_state=acc_state, accel_limits=(self.MIN_ACCEL, self.MAX_ACCEL))))
      self.assertEqual(should_tx, self._tx(self._long_control_msg(0, acc_state=acc_state)))

  def test_cancel_accel(self):
    for accel_limits in ((self.MIN_ACCEL, 0), (0, self.MAX_ACCEL)):
      self.assertFalse(self._tx(self._long_control_msg(0, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"], accel_limits=accel_limits)))

  def test_no_aeb(self):
    for aeb_event in range(4):
      should_tx = aeb_event == 0
      ret = self._tx(self._long_control_msg(10, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"], aeb_event=aeb_event))
      self.assertEqual(ret, should_tx)

  def test_stock_aeb_no_cancel(self):
    # No passthrough logic since we always forward DAS_control,
    # but ensure we can't send cancel cmd while stock AEB is active
    no_aeb_msg = self._long_control_msg(10, acc_state=self.acc_states["ACC_CANCEL_GENERIC_SILENT"], aeb_event=0)
    no_aeb_msg_cam = self._long_control_msg(10, aeb_event=0, bus=2)
    aeb_msg_cam = self._long_control_msg(10, aeb_event=1, bus=2)

    # stock system sends no AEB -> no forwarding, and OP is allowed to TX
    self.assertEqual(1, self._rx(no_aeb_msg_cam))
    self.assertEqual(0, self.safety.safety_fwd_hook(2, no_aeb_msg_cam[0].addr))
    self.assertTrue(self._tx(no_aeb_msg))

    # stock system sends AEB -> forwarding, and OP is not allowed to TX
    self.assertEqual(1, self._rx(aeb_msg_cam))
    self.assertEqual(0, self.safety.safety_fwd_hook(2, aeb_msg_cam[0].addr))
    self.assertFalse(self._tx(no_aeb_msg))


class TestTeslaLongitudinalSafety(TestTeslaSafetyBase):
  SAFETY_PARAM = Panda.FLAG_TESLA_LONG_CONTROL

  RELAY_MALFUNCTION_ADDRS = {0: (MSG_DAS_steeringControl, MSG_APS_eacMonitor, MSG_DAS_Control)}
  FWD_BLACKLISTED_ADDRS = {2: [MSG_DAS_steeringControl, MSG_APS_eacMonitor, MSG_DAS_Control]}

  def test_no_aeb(self):
    for aeb_event in range(4):
      self.assertEqual(self._tx(self._long_control_msg(10, aeb_event=aeb_event)), aeb_event == 0)

  def test_stock_aeb_passthrough(self):
    no_aeb_msg = self._long_control_msg(10, aeb_event=0)
    no_aeb_msg_cam = self._long_control_msg(10, aeb_event=0, bus=2)
    aeb_msg_cam = self._long_control_msg(10, aeb_event=1, bus=2)

    # stock system sends no AEB -> no forwarding, and OP is allowed to TX
    self.assertEqual(1, self._rx(no_aeb_msg_cam))
    self.assertEqual(-1, self.safety.safety_fwd_hook(2, no_aeb_msg_cam[0].addr))
    self.assertTrue(self._tx(no_aeb_msg))

    # stock system sends AEB -> forwarding, and OP is not allowed to TX
    self.assertEqual(1, self._rx(aeb_msg_cam))
    self.assertEqual(0, self.safety.safety_fwd_hook(2, aeb_msg_cam[0].addr))
    self.assertFalse(self._tx(no_aeb_msg))

  def test_max_accel_alone(self):
    for controls_allowed, max_accel in ((True, self.MAX_ACCEL + 0.1), (False, 1)):
      self.safety.set_controls_allowed(controls_allowed)
      self.assertFalse(self._tx(self._long_control_msg(0, accel_limits=(0, max_accel))), controls_allowed)

  def test_prevent_reverse(self):
    # Note: Tesla can reverse while at a standstill if both accel_min and accel_max are negative.
    self.safety.set_controls_allowed(True)

    # accel_min and accel_max are positive
    self.assertTrue(self._tx(self._long_control_msg(set_speed=10, accel_limits=(1.1, 0.8))))
    self.assertTrue(self._tx(self._long_control_msg(set_speed=0, accel_limits=(1.1, 0.8))))

    # accel_min and accel_max are both zero
    self.assertTrue(self._tx(self._long_control_msg(set_speed=10, accel_limits=(0, 0))))
    self.assertTrue(self._tx(self._long_control_msg(set_speed=0, accel_limits=(0, 0))))

    # accel_min and accel_max have opposing signs
    self.assertTrue(self._tx(self._long_control_msg(set_speed=10, accel_limits=(-0.8, 1.3))))
    self.assertTrue(self._tx(self._long_control_msg(set_speed=0, accel_limits=(0.8, -1.3))))
    self.assertTrue(self._tx(self._long_control_msg(set_speed=0, accel_limits=(0, -1.3))))

    # accel_min and accel_max are negative
    self.assertFalse(self._tx(self._long_control_msg(set_speed=10, accel_limits=(-1.1, -0.6))))
    self.assertFalse(self._tx(self._long_control_msg(set_speed=0, accel_limits=(-0.6, -1.1))))
    self.assertFalse(self._tx(self._long_control_msg(set_speed=0, accel_limits=(-0.1, -0.1))))


class TestTeslaHW1SafetyBase(TestTeslaSafetyBase):

  RELAY_MALFUNCTION_ADDRS = {0: (MSG_DAS_steeringControl,)}
  FWD_BLACKLISTED_ADDRS = {2: [MSG_DAS_steeringControl]}
  TX_MSGS = [[MSG_DAS_steeringControl, 0], [MSG_DAS_Control, 0]]

  STANDSTILL_THRESHOLD = 0

  AUTOPARK_FWD_ADDR = MSG_DAS_steeringControl
  OTHER_STEER_TYPE_DBC = TESLA_DBC

  RX_MSGS = {
    "BrakeMessage": 0,
    "DAS_control": 2,
    "DAS_steeringControl": 2,
    "DI_state": 0,
    "DI_torque1": 0,
    "DI_torque2": 0,
    "EPAS_sysStatus": 0,
    "ESP_B": 0,
  }

  # BrakeMessage has no checksum or counter, and ESP_B's only covers ESP_vehicleSpeed, ESP_vehicleSpeedQF, and ESP_BCounter
  RX_BITS_WITHOUT_CHECKSUM = {
    "BrakeMessage": tuple(range(64)),
    "ESP_B": (*range(32), 58, 63),
  }

  # driverBrakeStatus 0 and 3 are undefined
  RX_QUALITY_FLAGS = {
    "BrakeMessage": {"driverBrakeStatus": (1, 2)},
  }

  def setUp(self):
    super().setUp()
    self.packer = CANPackerPanda(TESLA_HW1_DBC)
    self.VM = VehicleModel(get_safety_CP(hw1=True))
    self.define = CANDefine(TESLA_HW1_DBC)
    self.acc_states = {d: v for v, d in self.define.dv["DAS_control"]["DAS_accState"].items()}

    # the camera commands Autopark/Summon
    self.autopark_states = {"SELFPARK_STARTED": self.acc_states["APC_SELFPARK_START"]}
    self.active_autopark_states = range(5, 12)

    self.steer_control_types = {"NONE": 0, "ANGLE_CONTROL": 1, "LANE_KEEP_ASSIST": 2}

  @staticmethod
  def _can_speed(speed):
    # match DI_vehicleSpeed rounding on CAN, 0.05 mph
    return away_round(speed / CV.MPH_TO_MS / 0.05) * 0.05 * CV.MPH_TO_MS

  @staticmethod
  def _can_speed_2(speed):
    # match ESP_vehicleSpeed rounding on CAN, 0.01 kph
    return away_round(speed * 3.6 / 0.01) * 0.01 / 3.6

  def _angle_meas_msg(self, angle: float, hands_on_level: int = 0, eac_status: int = 1, eac_error_code: int = 0):
    values = {"EPAS_internalSAS": angle, "EPAS_handsOnLevel": hands_on_level,
              "EPAS_eacStatus": eac_status, "EPAS_eacErrorCode": eac_error_code}
    return self.packer.make_can_msg_panda("EPAS_sysStatus", 0, values)

  def _user_brake_msg(self, brake):
    values = {"driverBrakeStatus": 2 if brake else 1}
    return self.packer.make_can_msg_panda("BrakeMessage", 0, values)

  def _speed_msg(self, speed):
    values = {"DI_vehicleSpeed": speed / CV.MPH_TO_MS}
    return self.packer.make_can_msg_panda("DI_torque2", 0, values)

  def _speed_msg_2(self, speed):
    values = {"ESP_vehicleSpeed": speed * 3.6, "ESP_vehicleSpeedQF": 1}
    return self.packer.make_can_msg_panda("ESP_B", 0, values)

  def _vehicle_moving_msg(self, speed: float):
    return self._speed_msg(speed)

  def _user_gas_msg(self, gas):
    values = {"DI_pedalPos": gas}
    return self.packer.make_can_msg_panda("DI_torque1", 0, values)

  def _pcm_status_msg(self, enable, autopark_state=0):
    self.assertTrue(self._rx(self._long_control_msg(0, acc_state=autopark_state, bus=2)))
    values = {"DI_cruiseState": 2 if enable else 0}
    return self.packer.make_can_msg_panda("DI_state", 0, values)

  def test_reverse_speed(self):
    for speed in (0.5, 1.0, 5.0):
      self._reset_speed_measurement(-speed)
      self.assertAlmostEqual(self.safety.get_vehicle_speed_max() / VEHICLE_SPEED_FACTOR, speed, delta=0.05)
      self.assertTrue(self.safety.get_vehicle_moving())

  def test_autopark_end(self):
    # however the camera ends it, controls stay off until cruise is turned on afterwards
    self._rx(self._pcm_status_msg(False, self.acc_states["APC_SELFPARK_START"]))
    for state in ("APC_SELFPARK_START", "APC_PAUSE", "APC_ABORT", "APC_UNPARK_COMPLETE"):
      self._rx(self._pcm_status_msg(True, self.acc_states[state]))
      self.assertFalse(self.safety.get_controls_allowed(), state)

    self._rx(self._pcm_status_msg(False))
    self.assertFalse(self.safety.get_controls_allowed())
    self._rx(self._pcm_status_msg(True))
    self.assertTrue(self.safety.get_controls_allowed())

  def test_cruise_states(self):
    # OVERRIDDEN: DI_cruiseState has 4 bits
    for state in range(16):
      self._rx(self._pcm_status_msg(False))
      self._rx(self.packer.make_can_msg_panda("DI_state", 0, {"DI_cruiseState": state}))
      self.assertEqual(state in (2, 3, 4, 6, 7), self.safety.get_controls_allowed())

  def test_steering_control_type(self):
    # OVERRIDDEN: DAS_steeringControlType has 2 bits
    self.safety.set_controls_allowed(True)
    for steer_control_type in range(4):
      should_tx = steer_control_type in (self.steer_control_types["NONE"],
                                         self.steer_control_types["ANGLE_CONTROL"])
      self.assertEqual(should_tx, self._tx(self._angle_cmd_msg(0, state=steer_control_type)))

  def test_model3_y_msgs_ignored(self):
    # HW1 has other messages at some of the addresses Model 3/Y are read from, such as 0x145
    packer = CANPackerPanda(TESLA_DBC)
    self._reset_speed_measurement(10)
    self.safety.set_controls_allowed(True)

    self.assertTrue(self._rx(packer.make_can_msg_panda("ESP_status", 0, {"ESP_driverBrakeApply": 2})))
    self.assertTrue(self._rx(packer.make_can_msg_panda("DI_speed", 0, {"DI_vehicleSpeed": 100})))
    self.assertTrue(self._rx(packer.make_can_msg_panda("DI_state", 0, {"DI_cruiseState": 0, "DI_autoparkState": 3})))

    self.assertFalse(self.safety.get_brake_pressed_prev())
    self.assertAlmostEqual(self.safety.get_vehicle_speed_max() / VEHICLE_SPEED_FACTOR, 10, delta=0.05)
    self.assertTrue(self.safety.get_controls_allowed())

    self.assertFalse(self._tx(packer.make_can_msg_panda("APS_eacMonitor", 0, {"APS_eacAllow": 1})))


class TestTeslaHW1StockSafety(TestTeslaHW1SafetyBase, TestTeslaStockSafety):
  SAFETY_PARAM = Panda.FLAG_TESLA_HW1


class TestTeslaHW1LongitudinalSafety(TestTeslaHW1SafetyBase, TestTeslaLongitudinalSafety):
  SAFETY_PARAM = Panda.FLAG_TESLA_HW1 | Panda.FLAG_TESLA_LONG_CONTROL

  RELAY_MALFUNCTION_ADDRS = {0: (MSG_DAS_steeringControl, MSG_DAS_Control)}
  FWD_BLACKLISTED_ADDRS = {2: [MSG_DAS_steeringControl, MSG_DAS_Control]}


class TestTeslaIgnition(unittest.TestCase):

  def setUp(self):
    self.packer = CANPackerPanda(TESLA_DBC)
    self.safety = libpanda_py.libpanda

  def _ignition_msg(self, power_state, counter, bus=0):
    return self.packer.make_can_msg_panda("VCFRONT_LVPowerState", bus,
                                          {"VCFRONT_LVPowerStateCounter": counter % 16, "VCFRONT_vehiclePowerState": power_state})

  def _check_ignition(self, msg, read, ignition):
    # each message read resets the panda's ignition timeout
    self.safety.set_ignition_can_cnt(2)
    self.safety.ignition_can_hook(msg)
    self.assertEqual(0 if read else 2, self.safety.get_ignition_can_cnt())
    self.assertEqual(ignition, self.safety.get_ignition_can())

  def _start_with(self, ignition, counter=1):
    # a repeated counter isn't read, so the counter before it doesn't matter
    for i in (counter - 1, counter - 1, counter):
      self.safety.ignition_can_hook(self._ignition_msg(3 if ignition else 0, i))
    self.assertEqual(ignition, self.safety.get_ignition_can())

  def test_ignition_values(self):
    for ignition in (True, False):
      for power_state in range(4):
        self._start_with(ignition)
        self._check_ignition(self._ignition_msg(power_state, 2), True, power_state == 3)  # VEHICLE_POWER_STATE_DRIVE

  def test_ignition_counter(self):
    # a skipped or repeated counter is not read, in either direction, and the next consecutive one is
    for ignition in (True, False):
      for counter in range(16):
        self._start_with(ignition, counter)
        power_state = 0 if ignition else 3
        self._check_ignition(self._ignition_msg(power_state, counter), False, ignition)
        self._check_ignition(self._ignition_msg(power_state, counter + 2), False, ignition)
        self._check_ignition(self._ignition_msg(power_state, counter + 3), True, not ignition)

  def test_ignition_wrong_bus_or_length(self):
    for ignition in (True, False):
      self._start_with(ignition)
      power_state = 0 if ignition else 3
      for bus in (1, 2):
        self._check_ignition(self._ignition_msg(power_state, 2, bus), False, ignition)
      self._check_ignition(libpanda_py.make_CANPacket(0x221, 0, bytes([power_state << 5, 0, 0, 0, 0, 0, 2 << 4])), False, ignition)

  def test_ignition_subaru(self):
    # Subaru's ES_Distance has the same address, with its counter in another byte
    packer = CANPackerPanda("subaru_global_2017_generated")
    for signal_5 in range(256):
      self._start_with(False, signal_5 >> 4)
      for counter in range(16):
        self._check_ignition(packer.make_can_msg_panda("ES_Distance", 0, {"COUNTER": counter, "Signal5": signal_5}), False, False)


class TestTeslaHW1Ignition(unittest.TestCase):

  def setUp(self):
    self.packer = CANPackerPanda(TESLA_HW1_DBC)
    self.safety = libpanda_py.libpanda

  def _ignition_msg(self, ignition, counter, bus=0):
    return self.packer.make_can_msg_panda("GTW_status", bus, {"GTW_statusCounter": counter % 16, "GTW_driveRailReq": ignition})

  def _check_ignition(self, msg, read, ignition):
    # each message read resets the panda's ignition timeout
    self.safety.set_ignition_can_cnt(2)
    self.safety.ignition_can_hook(msg)
    self.assertEqual(0 if read else 2, self.safety.get_ignition_can_cnt())
    self.assertEqual(ignition, self.safety.get_ignition_can())

  def _start_with(self, ignition, counter=1):
    # a repeated counter isn't read, so the counter before it doesn't matter
    for i in (counter - 1, counter - 1, counter):
      self.safety.ignition_can_hook(self._ignition_msg(ignition, i))
    self.assertEqual(ignition, self.safety.get_ignition_can())

  def test_ignition_values(self):
    for ignition in (True, False):
      for value in (True, False):
        self._start_with(ignition)
        self._check_ignition(self._ignition_msg(value, 2), True, value)

  def test_ignition_counter(self):
    # a skipped or repeated counter is not read, in either direction, and the next consecutive one is
    for ignition in (True, False):
      for counter in range(16):
        self._start_with(ignition, counter)
        self._check_ignition(self._ignition_msg(not ignition, counter), False, ignition)
        self._check_ignition(self._ignition_msg(not ignition, counter + 2), False, ignition)
        self._check_ignition(self._ignition_msg(not ignition, counter + 3), True, not ignition)

  def test_ignition_checksum(self):
    # a message with a wrong checksum isn't read, and the next one has no counter to follow
    for ignition in (True, False):
      self._start_with(ignition, 14)
      msg = self._ignition_msg(not ignition, 15)
      msg[0].data[7] ^= 1
      self._check_ignition(msg, False, ignition)
      self._check_ignition(self._ignition_msg(not ignition, 0), False, ignition)
      self._check_ignition(self._ignition_msg(not ignition, 1), True, not ignition)

  def test_ignition_wrong_bus_or_length(self):
    for ignition in (True, False):
      self._start_with(ignition)
      for bus in (1, 2):
        self._check_ignition(self._ignition_msg(not ignition, 2, bus), False, ignition)
      msg = self._ignition_msg(not ignition, 2)
      self._check_ignition(libpanda_py.make_CANPacket(0x348, 0, bytes(msg[0].data[0:8]) + bytes(4)), False, ignition)

  def test_ignition_psa(self):
    # PSA's Dyn2_CMM has the same address and length, and engine data where the ignition and the counter are
    self._start_with(False)
    for counter in range(32):
      msg = libpanda_py.make_CANPacket(0x348, 0, bytes([1, 50, 0, 50, 0, 0, counter % 16, 0]))
      self._check_ignition(msg, False, False)


if __name__ == "__main__":
  unittest.main()
