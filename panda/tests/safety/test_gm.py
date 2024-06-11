#!/usr/bin/env python3
import itertools
import unittest
from openpilot.selfdrive.car import create_gas_interceptor_command, gen_empty_fingerprint
from openpilot.selfdrive.car.gm import gmcan
from openpilot.selfdrive.car.gm.fingerprints import FALLBACK_FINGERPRINTS, FINGERPRINTS
from openpilot.selfdrive.car.gm.interface import CarInterface
from openpilot.selfdrive.car.gm.tests.test_gm import VOLT_ASCM_MESSAGES
from openpilot.selfdrive.car.gm.values import CAR, PEDAL_MAX, CanBus, CarControllerParams, GMSafetyFlags
from panda import Panda
from panda.tests.libpanda import libpanda_py
import panda.tests.safety.common as common
from panda.tests.safety.common import CANPackerPanda
from parameterized import parameterized_class
from unittest import mock


class Buttons:
  UNPRESS = 1
  RES_ACCEL = 2
  DECEL_SET = 3
  CANCEL = 6


# OPGM variables
GM_ASCM_TX_MSGS = {(0xA1, 1, 7), (0x180, 0, 4), (0x2CB, 0, 8), (0x306, 1, 8), (0x308, 1, 7), (0x310, 1, 2), (0x315, 2, 5), (0x370, 0, 6),
                   (0x409, 0, 7), (0x40A, 0, 7)}
GM_CAMERA_LONG_TX_MSGS = {(0x180, 0, 4), (0x184, 2, 8), (0x200, 0, 6), (0x2CB, 0, 8), (0x315, 0, 5), (0x370, 0, 6)}
GM_CAMERA_TX_MSGS = {(0x180, 0, 4), (0x184, 2, 8), (0x1E1, 2, 7)}
GM_NO_ACC_TX_MSGS = {(0x180, 0, 4), (0x184, 2, 8), (0x1E1, 0, 7), (0x200, 0, 6)}

GM_RX_ASCM_BRAKE = ((0xBE, 0, 6, False, 0, False, 10), (0xBE, 0, 7, False, 0, False, 10), (0xBE, 0, 8, False, 0, False, 10))
GM_RX_COMMON = {((0xC9, 0, 8, False, 0, False, 10),), ((0x184, 0, 8, False, 0, False, 10),), ((0x1C4, 0, 8, False, 0, False, 10),),
                ((0x1E1, 0, 7, False, 0, False, 10),), ((0x34A, 0, 5, False, 0, False, 10),)}
GM_RX_EBCM_BRAKE = ((0xF1, 0, 6, False, 0, False, 10),)
GM_RX_INTERCEPTOR = ((0x201, 0, 6, True, 15, False, 50),)
GM_RX_REGEN = ((0xBD, 0, 7, False, 0, False, 40),)

GM_BRAKE_MSGS = {0xBE: (6, 1, range(8), range(8, 0x100)),
                 0xC9: (8, 5, range(0, 0x100, 2), range(1, 0x100, 2)),
                 0xF1: (6, 1, range(8), range(8, 0x100))}

GM_CAMERA_PEDAL_CAR = Panda.FLAG_GM_GAS_INTERCEPTOR | Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_HW_CAM_LONG
GM_ASCM_VOLT_PEDAL_CAR = GM_CAMERA_PEDAL_CAR | GMSafetyFlags.EV.value | Panda.FLAG_GM_HW_ASCM_LONG
GM_NO_ACC_CAR = Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_NO_ACC
GM_NO_ACC_PCM_CRUISE_CAR = GM_NO_ACC_CAR | Panda.FLAG_GM_NO_ACC_PCM_CRUISE
GM_NO_ACC_PEDAL_CAR = GMSafetyFlags.EV.value | Panda.FLAG_GM_GAS_INTERCEPTOR | Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_NO_ACC
GM_VOLT_ASCM_CAR = GMSafetyFlags.EV.value | GMSafetyFlags.NO_ACCELERATOR_POS.value | Panda.FLAG_GM_HW_CAM

GM_EV_OPTIONS = (0, GMSafetyFlags.EV.value)
GM_LONG_OPTIONS = (0, Panda.FLAG_GM_HW_CAM_LONG)
GM_EV_LONG_OPTIONS = tuple(ev | long for ev in GM_EV_OPTIONS for long in GM_LONG_OPTIONS)

# 66% of the pedal in each command's own units
GM_MAX_GAS_COMMANDS = (1943, 972)

# 7% of the pedal in each command's own units, the tap that has the car's own cruise let go of a stop. The Volt's pedal has its own scales
GM_TAP_MAX_GAS_COMMANDS = (747, 375)
GM_VOLT_MAX_GAS_COMMANDS = (411, 804)

GM_REAL_CARS = ((0, GM_EV_OPTIONS),
                (GM_ASCM_VOLT_PEDAL_CAR, (0,)),
                (GM_CAMERA_PEDAL_CAR, GM_EV_OPTIONS),
                (GM_NO_ACC_CAR, GM_EV_LONG_OPTIONS),
                (GM_NO_ACC_PCM_CRUISE_CAR, GM_LONG_OPTIONS),
                (GM_NO_ACC_PEDAL_CAR, (0,)),
                (GM_VOLT_ASCM_CAR, (0,)),
                (Panda.FLAG_GM_HW_CAM, GM_EV_LONG_OPTIONS))

GM_FLAG_COMBOS = [flags | option for flags, options in GM_REAL_CARS for option in options]
GM_HELD_OUT_COMBOS = {GM_ASCM_VOLT_PEDAL_CAR, GM_CAMERA_PEDAL_CAR, GM_CAMERA_PEDAL_CAR | GMSafetyFlags.EV.value,
                      GM_NO_ACC_CAR | Panda.FLAG_GM_HW_CAM_LONG, GM_NO_ACC_PCM_CRUISE_CAR | Panda.FLAG_GM_HW_CAM_LONG}

libpanda_py.ffi.cdef("""
extern bool gm_cam_long;
extern bool gm_cc_long;
extern bool gm_ebcm_brake;
extern bool gm_hw_ascm_long;
extern bool gm_no_acc;
extern bool gm_no_acc_pcm_cruise;
extern bool gm_pcm_cruise;
extern unsigned int gm_hw;
extern const void *gm_long_limits;
""")


class GmLongitudinalBase(common.PandaCarSafetyTest, common.LongitudinalGasBrakeSafetyTest):
  # pylint: disable=no-member,abstract-method

  RELAY_MALFUNCTION_ADDRS = {0: (0x180, 0x2CB)}  # ASCMLKASteeringCmd, ASCMGasRegenCmd

  MAX_POSSIBLE_BRAKE = 2 ** 12
  MAX_BRAKE = 400

  MAX_POSSIBLE_GAS = 2 ** 12

  PCM_CRUISE = False  # openpilot can control the PCM state if longitudinal

  def _send_brake_msg(self, brake):
    values = {"FrictionBrakeCmd": -brake}
    return self.packer_chassis.make_can_msg_panda("EBCMFrictionBrakeCmd", self.BRAKE_BUS, values)

  def _send_gas_msg(self, gas):
    values = {"GasRegenAlwaysOne": 1, "GasRegenAlwaysOne2": 1, "GasRegenAlwaysOne3": 1, "GasRegenCmd": gas}
    return self.packer.make_can_msg_panda("ASCMGasRegenCmd", 0, values)

  # override these tests from PandaCarSafetyTest, GM longitudinal uses button enable
  def _pcm_status_msg(self, enable):
    raise NotImplementedError

  def test_disable_control_allowed_from_cruise(self):
    pass

  def test_enable_control_allowed_from_cruise(self):
    pass

  def test_cruise_engaged_prev(self):
    pass

  def test_set_resume_buttons(self):
    """
      SET and RESUME enter controls allowed on their falling and rising edges, respectively.
    """
    for btn_prev in range(8):
      for btn_cur in range(8):
        with self.subTest(btn_prev=btn_prev, btn_cur=btn_cur):
          self._rx(self._button_msg(btn_prev))
          self.safety.set_controls_allowed(0)
          for _ in range(10):
            self._rx(self._button_msg(btn_cur))

          should_enable = btn_cur != Buttons.DECEL_SET and btn_prev == Buttons.DECEL_SET
          should_enable = should_enable or (btn_cur == Buttons.RES_ACCEL and btn_prev != Buttons.RES_ACCEL)
          should_enable = should_enable and btn_cur != Buttons.CANCEL
          self.assertEqual(should_enable, self.safety.get_controls_allowed())

  def test_reengage_resets_heartbeat_mismatches(self):
    for btn in (Buttons.DECEL_SET, Buttons.RES_ACCEL):
      self.safety.set_controls_allowed(1)
      self.safety.set_heartbeat_engaged_mismatches(2)
      self._rx(self._button_msg(btn))
      self._rx(self._button_msg(Buttons.UNPRESS))
      self.assertEqual(0, self.safety.get_heartbeat_engaged_mismatches())

  def test_cancel_button(self):
    self.safety.set_controls_allowed(1)
    self._rx(self._button_msg(Buttons.CANCEL))
    self.assertFalse(self.safety.get_controls_allowed())


class TestGmSafetyBase(common.PandaCarSafetyTest, common.DriverTorqueSteeringSafetyTest):
  STANDSTILL_THRESHOLD = 10 * 0.0311
  # Ensures ASCM is off on ASCM cars, and relay is not malfunctioning for camera-ACC cars
  RELAY_MALFUNCTION_ADDRS = {0: (0x180,)}  # ASCMLKASteeringCmd
  BUTTONS_BUS = 0  # rx or tx
  BRAKE_BUS = 0  # tx only

  MAX_RATE_UP = 10
  MAX_RATE_DOWN = 15
  MAX_TORQUE = 300
  MAX_RT_DELTA = 128
  RT_INTERVAL = 250000
  DRIVER_TORQUE_ALLOWANCE = 65
  DRIVER_TORQUE_FACTOR = 4

  PCM_CRUISE = True  # openpilot is tied to the PCM state if not longitudinal

  EXTRA_SAFETY_PARAM = 0

  @classmethod
  def setUpClass(cls):
    if cls.__name__ == "TestGmSafetyBase":
      cls.packer = None
      cls.safety = None
      raise unittest.SkipTest

  def setUp(self):
    self.packer = CANPackerPanda("gm_global_a_powertrain_generated")
    self.packer_chassis = CANPackerPanda("gm_global_a_chassis")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_GM, 0)
    self.safety.init_tests()

  def _pcm_status_msg(self, enable):
    if self.PCM_CRUISE:
      values = {"CruiseState": enable}
      return self.packer.make_can_msg_panda("AcceleratorPedal2", 0, values)
    else:
      raise NotImplementedError

  def _speed_msg(self, speed):
    values = {"%sWheelSpd" % s: speed for s in ["RL", "RR"]}
    return self.packer.make_can_msg_panda("EBCMWheelSpdRear", 0, values)

  def _user_brake_msg(self, brake):
    # GM safety has a brake threshold of 8
    values = {"BrakePedalPos": 8 if brake else 0}
    return self.packer.make_can_msg_panda("ECMAcceleratorPos", 0, values)

  def _user_regen_msg(self, regen):
    values = {"RegenPaddle": 2 if regen else 0}
    return self.packer.make_can_msg_panda("EBCMRegenPaddle", 0, values)

  def _user_gas_msg(self, gas):
    values = {"AcceleratorPedal2": 1 if gas else 0}
    if self.PCM_CRUISE:
      # Fill CruiseState with expected value if the safety mode reads cruise state from gas msg
      values["CruiseState"] = self.safety.get_controls_allowed()
    return self.packer.make_can_msg_panda("AcceleratorPedal2", 0, values)

  def _torque_driver_msg(self, torque):
    # Safety tests assume driver torque is an int, use DBC factor
    values = {"LKADriverAppldTrq": torque * 0.01}
    return self.packer.make_can_msg_panda("PSCMStatus", 0, values)

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"LKASteeringCmd": torque, "LKASteeringCmdActive": steer_req}
    return self.packer.make_can_msg_panda("ASCMLKASteeringCmd", 0, values)

  def _button_msg(self, buttons):
    values = {"ACCButtons": buttons}
    return self.packer.make_can_msg_panda("ASCMSteeringButton", self.BUTTONS_BUS, values)


class TestGmAscmSafety(GmLongitudinalBase, TestGmSafetyBase):
  TX_MSGS = [[0x180, 0], [0x409, 0], [0x40A, 0], [0x2CB, 0], [0x370, 0],  # pt bus
             [0xA1, 1], [0x306, 1], [0x308, 1], [0x310, 1],  # obs bus
             [0x315, 2]]  # ch bus
  FWD_BLACKLISTED_ADDRS: dict[int, list[int]] = {}
  FWD_BUS_LOOKUP: dict[int, int] = {}
  BRAKE_BUS = 2

  MAX_GAS = 3072
  MIN_GAS = 1404 # maximum regen
  INACTIVE_GAS = 1404

  def setUp(self):
    self.packer = CANPackerPanda("gm_global_a_powertrain_generated")
    self.packer_chassis = CANPackerPanda("gm_global_a_chassis")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_GM, self.EXTRA_SAFETY_PARAM)
    self.safety.init_tests()


class TestGmAscmEVSafety(TestGmAscmSafety):
  EXTRA_SAFETY_PARAM = GMSafetyFlags.EV.value


class TestGmCameraSafetyBase(TestGmSafetyBase):

  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  @classmethod
  def setUpClass(cls):
    if cls.__name__ == "TestGmCameraSafetyBase":
      cls.packer = None
      cls.safety = None
      raise unittest.SkipTest

  def _user_brake_msg(self, brake):
    values = {"BrakePressed": brake}
    return self.packer.make_can_msg_panda("ECMEngineStatus", 0, values)


class TestGmCameraSafety(TestGmCameraSafetyBase):
  TX_MSGS = [[0x180, 0],  # pt bus
             [0x184, 2]]  # camera bus
  FWD_BLACKLISTED_ADDRS = {2: [0x180], 0: [0x184]}  # block LKAS message and PSCMStatus
  BUTTONS_BUS = 2  # tx only

  def setUp(self):
    self.packer = CANPackerPanda("gm_global_a_powertrain_generated")
    self.packer_chassis = CANPackerPanda("gm_global_a_chassis")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_GM, Panda.FLAG_GM_HW_CAM | self.EXTRA_SAFETY_PARAM)
    self.safety.init_tests()

  def test_buttons(self):
    # Only CANCEL button is allowed while cruise is enabled
    self.safety.set_controls_allowed(0)
    for btn in range(8):
      self.assertFalse(self._tx(self._button_msg(btn)))

    self.safety.set_controls_allowed(1)
    for btn in range(8):
      self.assertFalse(self._tx(self._button_msg(btn)))

    for enabled in (True, False):
      self._rx(self._pcm_status_msg(enabled))
      self.assertEqual(enabled, self._tx(self._button_msg(Buttons.CANCEL)))


class TestGmCameraEVSafety(TestGmCameraSafety):
  EXTRA_SAFETY_PARAM = GMSafetyFlags.EV.value


class TestGmCameraLongitudinalSafety(GmLongitudinalBase, TestGmCameraSafetyBase):
  TX_MSGS = [[0x180, 0], [0x315, 0], [0x2CB, 0], [0x370, 0],  # pt bus
             [0x184, 2]]  # camera bus
  FWD_BLACKLISTED_ADDRS = {2: [0x180, 0x2CB, 0x370, 0x315], 0: [0x184]}  # block LKAS, ACC messages and PSCMStatus
  BUTTONS_BUS = 0  # rx only

  MAX_GAS = 3400
  MIN_GAS = 1514 # maximum regen
  INACTIVE_GAS = 1554

  def setUp(self):
    self.packer = CANPackerPanda("gm_global_a_powertrain_generated")
    self.packer_chassis = CANPackerPanda("gm_global_a_chassis")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_GM, Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_HW_CAM_LONG | self.EXTRA_SAFETY_PARAM)
    self.safety.init_tests()


class TestGmCameraLongitudinalEVSafety(TestGmCameraLongitudinalSafety):
  EXTRA_SAFETY_PARAM = GMSafetyFlags.EV.value


# OPGM variables
def car_code_params():
  produced = set()
  for candidate, experimental_long, pedal in itertools.product(CAR, (False, True), (False, True)):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.CAMERA][0x320] = 6
    fingerprint[CanBus.POWERTRAIN][0x1E1] = 7

    if pedal:
      fingerprint[CanBus.POWERTRAIN][0x201] = 6

    CP = CarInterface.get_params(candidate, fingerprint, [], experimental_long, False)
    produced.add(CP.safetyConfigs[0].safetyParam)

  return produced


def gm_msg(addr, length, values, bus=0):
  data = bytearray(length)
  for index, value in values.items():
    data[index] = value

  return common.make_msg(bus, addr, length, data)


def pedal_within_limits(data, max_gas_commands):
  return int.from_bytes(data[:2], "big") <= max_gas_commands[0] and int.from_bytes(data[2:4], "big") <= max_gas_commands[1]


class GmInterceptorBase(common.GasInterceptorSafetyTest):
  GAS_PRESSED_THRESHOLD = 550

  PEDAL_DBC = "gm_global_a_powertrain_generated"

  MAX_PEDAL = PEDAL_MAX

  MAX_GAS_COMMANDS = GM_MAX_GAS_COMMANDS

  def _check_gas_cmds(self, nonzero_allowed):
    for data in self.ZERO_GAS_CMDS:
      self.assertTrue(self._tx(self._gas_cmd_msg(data)), data)

    for data in self.NONZERO_GAS_CMDS:
      self.assertEqual(nonzero_allowed and pedal_within_limits(data, self.MAX_GAS_COMMANDS), self._tx(self._gas_cmd_msg(data)), data)

  def test_gas_cmd_limits(self):
    self.safety.set_controls_allowed(True)

    packer = CANPackerPanda(self.PEDAL_DBC)

    for pedal, allowed in ((self.MAX_PEDAL, True), (self.MAX_PEDAL + 0.02, False), (1., False)):
      _, _, data, _ = create_gas_interceptor_command(packer, pedal, 0)
      self.assertEqual(allowed, self._tx(self._gas_cmd_msg(data)), pedal)

    max_gas_command, max_gas_command2 = self.MAX_GAS_COMMANDS

    for gas_command, gas_command2, allowed in ((max_gas_command, max_gas_command2, True), (max_gas_command + 1, 0, False), (0, max_gas_command2 + 1, False)):
      data = gas_command.to_bytes(2, "big") + gas_command2.to_bytes(2, "big") + b"\x00\x00"
      self.assertEqual(allowed, self._tx(self._gas_cmd_msg(data)), (gas_command, gas_command2))


class TestGmAscmVoltPedalSafety(GmInterceptorBase, TestGmCameraLongitudinalSafety):
  INACTIVE_GAS = 1404
  MAX_GAS = 3072
  MIN_GAS = 1404

  PEDAL_DBC = "gm_global_a_powertrain_volt_generated"

  MAX_PEDAL = CarControllerParams.SNG_INTERCEPTOR_GAS

  MAX_GAS_COMMANDS = GM_VOLT_MAX_GAS_COMMANDS

  def setUp(self):
    super().setUp()

    self.safety.set_safety_hooks(Panda.SAFETY_GM, GM_ASCM_VOLT_PEDAL_CAR)
    self.safety.init_tests()

  def _user_brake_msg(self, brake):
    if brake:
      position = 8
    else:
      position = 0

    return self.packer.make_can_msg_panda("EBCMBrakePedalPosition", 0, {"BrakePedalPosition": position})


class TestGmCameraCcLongSafety(TestGmCameraSafetyBase):
  PCM_CRUISE = False

  FWD_BLACKLISTED_ADDRS = TestGmCameraSafety.FWD_BLACKLISTED_ADDRS

  TX_MSGS = [[0x180, 0], [0x184, 2], [0x1E1, 0]]

  def setUp(self):
    super().setUp()

    self.safety.set_safety_hooks(Panda.SAFETY_GM, GM_NO_ACC_CAR)
    self.safety.init_tests()

  def _pcm_status_msg(self, enable):
    return self.packer.make_can_msg_panda("ECMEngineStatus", 0, {"CruiseActive": enable})

  def _user_brake_msg(self, brake):
    # The ECM reports the brake and cruise in one message, so this keeps cruise on for a test that has it or controls on
    cruise_on = self.safety.get_controls_allowed() or self.safety.get_cruise_engaged_prev()

    return self.packer.make_can_msg_panda("ECMEngineStatus", 0, {"BrakePressed": brake, "CruiseActive": cruise_on})


class TestGmCameraLongitudinalCcLongSafety(TestGmCameraCcLongSafety):
  def setUp(self):
    super().setUp()

    self.safety.set_safety_hooks(Panda.SAFETY_GM, Panda.FLAG_GM_HW_CAM_LONG | self.safety.get_current_safety_param())
    self.safety.init_tests()


class TestGmCameraLongitudinalInterceptorSafety(GmInterceptorBase, TestGmCameraLongitudinalSafety):
  MAX_PEDAL = CarControllerParams.SNG_INTERCEPTOR_GAS

  MAX_GAS_COMMANDS = GM_TAP_MAX_GAS_COMMANDS

  def setUp(self):
    super().setUp()

    self.safety.set_safety_hooks(Panda.SAFETY_GM, GM_CAMERA_PEDAL_CAR)
    self.safety.init_tests()


class TestGmCameraNoAccPcmCruiseSafety(TestGmCameraSafetyBase):
  FWD_BLACKLISTED_ADDRS = TestGmCameraSafety.FWD_BLACKLISTED_ADDRS

  TX_MSGS = TestGmCameraCcLongSafety.TX_MSGS

  def setUp(self):
    super().setUp()

    self.safety.set_safety_hooks(Panda.SAFETY_GM, GM_NO_ACC_PCM_CRUISE_CAR)
    self.safety.init_tests()


class TestGmCameraLongitudinalNoAccPcmCruiseSafety(TestGmCameraNoAccPcmCruiseSafety):
  def setUp(self):
    super().setUp()

    self.safety.set_safety_hooks(Panda.SAFETY_GM, Panda.FLAG_GM_HW_CAM_LONG | self.safety.get_current_safety_param())
    self.safety.init_tests()


class TestGmCameraNoAccPedalLongSafety(GmInterceptorBase, TestGmCameraLongitudinalSafety):
  FWD_BLACKLISTED_ADDRS = TestGmCameraSafety.FWD_BLACKLISTED_ADDRS
  RELAY_MALFUNCTION_ADDRS = TestGmSafetyBase.RELAY_MALFUNCTION_ADDRS

  TX_MSGS = TestGmCameraSafety.TX_MSGS

  def setUp(self):
    super().setUp()

    self.safety.set_safety_hooks(Panda.SAFETY_GM, GM_NO_ACC_PEDAL_CAR)
    self.safety.init_tests()

  def test_brake_safety_check(self):
    self._generic_limit_safety_check(self._send_brake_msg, self.MIN_BRAKE, self.MAX_BRAKE, 0, self.MAX_POSSIBLE_BRAKE, 1, msg_allowed=False)

  def test_gas_safety_check(self):
    self._generic_limit_safety_check(self._send_gas_msg, self.MIN_GAS, self.MAX_GAS, 0, self.MAX_POSSIBLE_GAS, 1, self.INACTIVE_GAS, msg_allowed=False)


@parameterized_class([{"SAFETY_PARAM": param} for param in GM_FLAG_COMBOS])
class TestGmFlagCombosBase(common.PandaSafetyTestBase):
  cnt_gas_sensor = 0

  def setUp(self):
    self.packer = CANPackerPanda("gm_global_a_powertrain_generated")
    self.packer_chassis = CANPackerPanda("gm_global_a_chassis")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_GM, self.SAFETY_PARAM)
    self.safety.init_tests()

    self.ascm_long = bool(self.SAFETY_PARAM & Panda.FLAG_GM_HW_ASCM_LONG)
    self.camera = bool(self.SAFETY_PARAM & Panda.FLAG_GM_HW_CAM)
    self.camera_long = self.camera and bool(self.SAFETY_PARAM & Panda.FLAG_GM_HW_CAM_LONG)
    self.ebcm_brake = self.ascm_long or bool(self.SAFETY_PARAM & GMSafetyFlags.NO_ACCELERATOR_POS)
    self.ev = bool(self.SAFETY_PARAM & GMSafetyFlags.EV)
    self.interceptor = bool(self.SAFETY_PARAM & Panda.FLAG_GM_GAS_INTERCEPTOR)
    self.no_acc = bool(self.SAFETY_PARAM & Panda.FLAG_GM_NO_ACC)
    self.no_acc_pcm_cruise = bool(self.SAFETY_PARAM & Panda.FLAG_GM_NO_ACC_PCM_CRUISE)
    self.cc_long = not self.interceptor and self.no_acc
    self.pcm = self.camera and not self.camera_long and not (self.interceptor and self.no_acc)
    self.cruise_from_cruise_msg = self.no_acc and not self.no_acc_pcm_cruise
    self.cruise_from_pcm_msg = (not self.no_acc and self.pcm) or self.no_acc_pcm_cruise

    self.brake_source = self._brake_source()
    self.max_gas_commands = self._max_gas_commands()

    self.rx_checks = self._rx_checks()
    self.tx_msgs = self._tx_msgs()

  def _brake_msg(self, pressed):
    length, index, released_values, pressed_values = GM_BRAKE_MSGS[self.brake_source]

    if pressed:
      value = pressed_values[0]
    else:
      value = released_values[0]

    return gm_msg(self.brake_source, length, {index: value})

  def _brake_source(self):
    if not self.camera:
      return 0xBE

    if self.ebcm_brake:
      return 0xF1

    return 0xC9

  def _button_msg(self, button, bus=0):
    return gm_msg(0x1E1, 7, {5: button << 4}, bus)

  def _check_buttons(self, cruise_on, longitudinal_allowed):
    for bus, button in itertools.product(range(3), range(8)):
      if button in (Buttons.DECEL_SET, Buttons.RES_ACCEL):
        allowed = bus == 0 and cruise_on and longitudinal_allowed and self.cc_long and not self.pcm
      else:
        allowed = button == Buttons.CANCEL and cruise_on

      on_send_list = (0x1E1, bus, 7) in self.tx_msgs
      self.assertEqual(allowed and on_send_list, self._tx(self._button_msg(button, bus)), (bus, button, cruise_on, longitudinal_allowed))

  def _check_gas_cmds(self, nonzero_allowed):
    on_send_list = (0x200, 0, 6) in self.tx_msgs

    for data in common.GasInterceptorSafetyTest.ZERO_GAS_CMDS:
      self.assertEqual(on_send_list and self.interceptor, self._tx(common.make_msg(0, 0x200, 6, data)), data)

    for data in common.GasInterceptorSafetyTest.NONZERO_GAS_CMDS:
      allowed = nonzero_allowed and on_send_list and pedal_within_limits(data, self.max_gas_commands) and self.interceptor
      self.assertEqual(allowed, self._tx(common.make_msg(0, 0x200, 6, data)), data)

  def _cruise_msg(self, cruise_on, brake_pressed=False, bus=0):
    # The ECM reports the brake and cruise in one message
    if cruise_on:
      return gm_msg(0xC9, 8, {3: 0x40, 5: brake_pressed}, bus)

    return gm_msg(0xC9, 8, dict.fromkeys(range(8), 0xFF) | {3: 0x3F, 5: 0xFE | brake_pressed}, bus)

  def _gas_sensor_msg(self, gas_pressed):
    if gas_pressed:
      gas = 0xFFFF
    else:
      gas = 0

    values = {"COUNTER_PEDAL": self.cnt_gas_sensor % 16, "INTERCEPTOR_GAS": gas, "INTERCEPTOR_GAS2": gas}
    self.__class__.cnt_gas_sensor += 1

    return self.packer.make_can_msg_panda("GAS_SENSOR", 0, values)

  def _max_gas_commands(self):
    if self.ascm_long:
      return GM_VOLT_MAX_GAS_COMMANDS

    if self.no_acc:
      return GM_MAX_GAS_COMMANDS

    return GM_TAP_MAX_GAS_COMMANDS

  def _moving_msg(self, moving):
    if moving:
      speed = 1
    else:
      speed = 0

    return self.packer.make_can_msg_panda("EBCMWheelSpdRear", 0, {"RLWheelSpd": speed, "RRWheelSpd": speed})

  def _pcm_msg(self, cruise_on, gas_pressed=False):
    if cruise_on:
      return gm_msg(0x1C4, 8, {1: 0x20, 5: gas_pressed})

    return gm_msg(0x1C4, 8, {1: 0x1F, 5: gas_pressed})

  def _regen_msg(self, regen):
    if regen:
      return gm_msg(0xBD, 7, {0: 0x10})

    return gm_msg(0xBD, 7, {})

  def _rx_checks(self):
    rx_checks = set(GM_RX_COMMON)

    if self.ev:
      rx_checks.add(GM_RX_REGEN)

    if self.ebcm_brake:
      rx_checks.add(GM_RX_EBCM_BRAKE)

    if self.interceptor:
      return rx_checks | {GM_RX_INTERCEPTOR}

    if self.ebcm_brake or self.no_acc:
      return rx_checks

    return rx_checks | {GM_RX_ASCM_BRAKE}

  def _send_brake_msg(self, brake):
    if self.camera:
      bus = 0
    else:
      bus = 2

    return self.packer_chassis.make_can_msg_panda("EBCMFrictionBrakeCmd", bus, {"FrictionBrakeCmd": -brake})

  def _send_gas_msg(self, gas):
    values = {"GasRegenAlwaysOne": 1, "GasRegenAlwaysOne2": 1, "GasRegenAlwaysOne3": 1, "GasRegenCmd": gas}

    return self.packer.make_can_msg_panda("ASCMGasRegenCmd", 0, values)

  def _tx_msgs(self):
    if not self.camera:
      return GM_ASCM_TX_MSGS

    if self.no_acc:
      return GM_NO_ACC_TX_MSGS

    if self.camera_long:
      return GM_CAMERA_LONG_TX_MSGS

    return GM_CAMERA_TX_MSGS

  def test_brake_source(self):
    for moving, (addr, (length, index, released_values, pressed_values)) in itertools.product((False, True), GM_BRAKE_MSGS.items()):
      self._rx(self._moving_msg(moving))

      for value in released_values:
        self._rx(gm_msg(addr, length, {index: value}))

        self.assertFalse(self.safety.get_brake_pressed_prev(), (hex(addr), value, moving))

      for value in pressed_values:
        self._rx(gm_msg(addr, length, {index: value}))

        self.assertEqual(addr == self.brake_source, self.safety.get_brake_pressed_prev(), (hex(addr), value, moving))

      other_bytes = {other: 0xFF for other in range(length) if other != index}

      self._rx(gm_msg(addr, length, other_bytes))

      self.assertFalse(self.safety.get_brake_pressed_prev(), (hex(addr), moving))

  def test_button_engagement(self):
    engages = not self.cc_long and not self.pcm

    for button_prev, button in itertools.product(range(8), repeat=2):
      self._rx(self._button_msg(button_prev))
      self.safety.set_controls_allowed(False)

      self._rx(self._button_msg(button))

      should_enable = button != Buttons.DECEL_SET and button_prev == Buttons.DECEL_SET
      should_enable = should_enable or (button == Buttons.RES_ACCEL and button_prev != Buttons.RES_ACCEL)
      should_enable = should_enable and button != Buttons.CANCEL
      self.assertEqual(engages and should_enable, self.safety.get_controls_allowed(), (button_prev, button))

    self.safety.set_controls_allowed(True)

    self._rx(self._button_msg(Buttons.CANCEL))

    self.assertEqual(not engages, self.safety.get_controls_allowed())

  def test_buttons(self):
    for pcm_on, cruise_on, gas_pressed, controls_allowed, brake_pressed, moving, regen in itertools.product((False, True), repeat=7):
      recorded_on = (self.cruise_from_cruise_msg and cruise_on) or (self.cruise_from_pcm_msg and pcm_on)

      msgs = [self._cruise_msg(cruise_on, brake_pressed), self._gas_sensor_msg(gas_pressed), self._pcm_msg(pcm_on, gas_pressed), self._regen_msg(regen),
              self._moving_msg(moving)]

      if self.brake_source != 0xC9:
        msgs.append(self._brake_msg(brake_pressed))

      for ordered_msgs in (msgs, msgs[::-1]):
        for msg in ordered_msgs:
          self._rx(msg)

        self.safety.set_controls_allowed(controls_allowed)

        self._check_buttons(recorded_on, controls_allowed and not gas_pressed)

  def test_cruise_from_cruise_msg(self):
    engages = self.cc_long and self.cruise_from_cruise_msg

    for regen, cruise_state in itertools.product((False, True), (1, 2)):
      cruise_on_msg = gm_msg(0xC9, 8, {3: cruise_state << 6})

      self._reset_safety_hooks()
      self._rx(self._regen_msg(regen))
      self._rx(self._cruise_msg(False))

      self.assertFalse(self.safety.get_controls_allowed(), (regen, cruise_state))

      for bus in (1, 2):
        self._rx(self._cruise_msg(True, bus=bus))

        self.assertFalse(self.safety.get_controls_allowed(), (bus, regen, cruise_state))

      self._rx(cruise_on_msg)

      self.assertEqual(engages, self.safety.get_controls_allowed(), (regen, cruise_state))

      self.safety.set_controls_allowed(False)

      self._rx(cruise_on_msg)

      self.assertFalse(self.safety.get_controls_allowed(), (regen, cruise_state))

      self.safety.set_controls_allowed(True)

      for bus in (1, 2):
        self._rx(self._cruise_msg(False, bus=bus))

        self.assertTrue(self.safety.get_controls_allowed(), (bus, regen, cruise_state))

      self._rx(self._cruise_msg(False))

      self.assertEqual(not engages, self.safety.get_controls_allowed(), (regen, cruise_state))

  def test_cruise_from_pcm_msg(self):
    engages = self.cruise_from_pcm_msg

    for regen, cruise_state in itertools.product((False, True), (1, 2)):
      cruise_on_msg = gm_msg(0x1C4, 8, {1: cruise_state << 5})

      self._reset_safety_hooks()
      self._rx(self._regen_msg(regen))
      self._rx(self._pcm_msg(False))

      self.assertFalse(self.safety.get_controls_allowed(), (regen, cruise_state))

      self._rx(cruise_on_msg)

      self.assertEqual(engages, self.safety.get_controls_allowed(), (regen, cruise_state))

      self.safety.set_controls_allowed(False)

      self._rx(cruise_on_msg)

      self.assertFalse(self.safety.get_controls_allowed(), (regen, cruise_state))

      self.safety.set_controls_allowed(True)

      self._rx(self._pcm_msg(False))

      self.assertEqual(not engages, self.safety.get_controls_allowed(), (regen, cruise_state))

  def test_forwarding(self):
    addrs = {0x1C4, 0x201, *(msg[0] for msg in GM_ASCM_TX_MSGS | GM_CAMERA_LONG_TX_MSGS | GM_CAMERA_TX_MSGS | GM_NO_ACC_TX_MSGS)}

    if self.camera_long and not self.cc_long:
      blacklisted_addrs = TestGmCameraLongitudinalSafety.FWD_BLACKLISTED_ADDRS
    else:
      blacklisted_addrs = TestGmCameraSafety.FWD_BLACKLISTED_ADDRS

    for (bus, destination), addr in itertools.product(((0, 2), (1, -1), (2, 0)), addrs):
      if self.camera and addr not in blacklisted_addrs.get(bus, []):
        expected = destination
      else:
        expected = -1

      self.assertEqual(expected, self.safety.safety_fwd_hook(bus, addr), (bus, hex(addr)))

  def test_gas_cmd(self):
    for gas_pressed, controls_allowed, cruise_on in itertools.product((False, True), repeat=3):
      self._rx(self._cruise_msg(cruise_on))
      self._rx(self._gas_sensor_msg(gas_pressed))
      self._rx(self._pcm_msg(cruise_on, gas_pressed))
      self.safety.set_controls_allowed(controls_allowed)

      self._check_gas_cmds(controls_allowed and not gas_pressed)

  def test_gas_cmd_brake_pressed(self):
    self._rx(self._brake_msg(True))
    self.safety.set_controls_allowed(True)

    self._check_gas_cmds(False)

    self._rx(self._brake_msg(False))

    self._check_gas_cmds(True)

  def test_gas_cmd_regen_braking(self):
    self._rx(self._regen_msg(True))
    self.safety.set_controls_allowed(True)

    self._check_gas_cmds(False)

    self._rx(self._regen_msg(False))

    self._check_gas_cmds(True)

  def test_gas_regen_cmd_fixed_bits(self):
    self.safety.set_controls_allowed(True)

    if self.ascm_long or not self.camera:
      limits = TestGmAscmSafety
    else:
      limits = TestGmCameraLongitudinalSafety

    for gas, idx, enabled, at_full_stop in itertools.product((limits.INACTIVE_GAS, limits.MAX_GAS), range(4), (False, True), (False, True)):
      addr, _, data, bus = gmcan.create_gas_regen_command(self.packer, CanBus.POWERTRAIN, gas, idx, enabled, at_full_stop)

      self.assertEqual((addr, bus, len(data)) in self.tx_msgs, self._tx(common.make_msg(bus, addr, len(data), data)))

      for bit in (8, 9, 10, 23, 24, 25, 26):
        wrong_data = bytearray(data)
        wrong_data[bit // 8] ^= 1 << bit % 8

        self.assertFalse(self._tx(common.make_msg(bus, addr, len(data), wrong_data)), bit)

  def test_gas_source(self):
    released_pcm_msg = self._pcm_msg(False)

    self._rx(self._pcm_msg(False, True))

    self.assertEqual(not self.interceptor, self.safety.get_gas_pressed_prev())

    self._rx(self._gas_sensor_msg(False))

    self.assertEqual(not self.interceptor, self.safety.get_gas_pressed_prev())

    self._rx(released_pcm_msg)

    self.assertFalse(self.safety.get_gas_pressed_prev())

    self._rx(self._gas_sensor_msg(True))

    self.assertEqual(self.interceptor, self.safety.get_gas_pressed_prev())

    self._rx(released_pcm_msg)

    self.assertEqual(self.interceptor, self.safety.get_gas_pressed_prev())

    self._rx(self._gas_sensor_msg(False))

    self.assertFalse(self.safety.get_gas_pressed_prev())

  def test_longitudinal_limits(self):
    tx_addrs = {msg[0] for msg in self.tx_msgs}

    if self.ascm_long or not self.camera:
      limits = TestGmAscmSafety
    else:
      limits = TestGmCameraLongitudinalSafety

    self._generic_limit_safety_check(self._send_brake_msg, limits.MIN_BRAKE, limits.MAX_BRAKE, 0, limits.MAX_POSSIBLE_BRAKE, 1,
                                     msg_allowed=0x315 in tx_addrs)
    self._generic_limit_safety_check(self._send_gas_msg, limits.MIN_GAS, limits.MAX_GAS, 0, limits.MAX_POSSIBLE_GAS, 1,
                                     limits.INACTIVE_GAS, msg_allowed=0x2CB in tx_addrs)

  def test_regen_source(self):
    self._rx(gm_msg(0xBD, 7, {0: 0x10}))

    self.assertTrue(self.safety.get_regen_braking_prev())

  def test_required_list(self):
    rx_checks, _ = common.safety_config_lists(self.safety)

    self.assertEqual(self.rx_checks, set(rx_checks))

  def test_required_messages_seen(self):
    msgs = [common.make_msg(0, rx_check[0][0], rx_check[0][2]) for rx_check in self.rx_checks if rx_check[0][0] != 0x201]

    if any(rx_check[0][0] == 0x201 for rx_check in self.rx_checks):
      msgs.append(self._gas_sensor_msg(False))

    for missing in [*msgs, None]:
      self._reset_safety_hooks()

      for msg in msgs:
        if msg is not missing:
          self.assertTrue(self._rx(msg))

      self.safety.set_controls_allowed(True)

      self.safety.safety_tick_current_safety_config()

      self.assertEqual(missing is None, self.safety.get_controls_allowed())
      self.assertEqual(missing is None, self.safety.safety_config_valid())

  def test_send_list(self):
    _, tx_msgs = common.safety_config_lists(self.safety)

    self.assertEqual(self.tx_msgs, set(tx_msgs))


class TestGmNoAccFlags(unittest.TestCase):
  def setUp(self):
    self.safety = libpanda_py.libpanda

  def rx_messages(self, param):
    self.safety.set_safety_hooks(Panda.SAFETY_GM, param)

    rx_checks, _ = common.safety_config_lists(self.safety)

    return [{(msg[0], msg[2]) for msg in rx_check} for rx_check in rx_checks]

  def setup_state(self, param):
    self.safety.set_safety_hooks(Panda.SAFETY_GM, param)

    return (self.safety.enable_gas_interceptor, self.safety.gm_cam_long, self.safety.gm_cc_long, self.safety.gm_ebcm_brake, self.safety.gm_hw,
            self.safety.gm_hw_ascm_long, self.safety.gm_long_limits, self.safety.gm_no_acc, self.safety.gm_no_acc_pcm_cruise, self.safety.gm_pcm_cruise,
            *common.safety_config_lists(self.safety))

  def test_other_modes(self):
    for param in GM_FLAG_COMBOS:
      if not param & Panda.FLAG_GM_NO_ACC:
        self.assertEqual(self.setup_state(param), self.setup_state(param | Panda.FLAG_GM_NO_ACC_PCM_CRUISE), param)

    # The Volt's flag only changes cars with ACC whose ACC commands openpilot sends through the camera harness, with a pedal
    for param in (0, GM_CAMERA_PEDAL_CAR | Panda.FLAG_GM_NO_ACC, GM_NO_ACC_PEDAL_CAR,
                  *(GM_CAMERA_PEDAL_CAR & ~flag for flag in (Panda.FLAG_GM_GAS_INTERCEPTOR, Panda.FLAG_GM_HW_CAM, Panda.FLAG_GM_HW_CAM_LONG))):
      self.assertEqual(self.setup_state(param), self.setup_state(param | Panda.FLAG_GM_HW_ASCM_LONG), param)

    # The flag for cars without 0xBE only changes electric cars with ACC on the camera harness, without a pedal
    for param in (GMSafetyFlags.EV.value, GM_CAMERA_PEDAL_CAR | GMSafetyFlags.EV.value, GM_NO_ACC_CAR | GMSafetyFlags.EV.value, Panda.FLAG_GM_HW_CAM):
      self.assertEqual(self.setup_state(param), self.setup_state(param | GMSafetyFlags.NO_ACCELERATOR_POS), param)

  def test_rx_checks(self):
    fingerprints_by_car = {
      **FALLBACK_FINGERPRINTS,
      CAR.CADILLAC_XT4: FINGERPRINTS[CAR.CADILLAC_XT4],
      CAR.CHEVROLET_TRAVERSE: FINGERPRINTS[CAR.CHEVROLET_TRAVERSE],
      CAR.CHEVROLET_VOLT_ASCM: [VOLT_ASCM_MESSAGES],
    }

    for candidate, fingerprints in fingerprints_by_car.items():
      rx_messages = self.rx_messages(CarInterface.get_non_essential_params(candidate).safetyConfigs[0].safetyParam)

      for index, fingerprint in enumerate(fingerprints):
        for messages in rx_messages:
          self.assertTrue(messages & fingerprint.items(), (candidate, index, messages))

  def test_volt_rx_checks(self):
    # The pedal Volt's messages are on every Volt, apart from the pedal's own, and its brake pedal position is 6 bytes on every one
    addresses = {address for messages in self.rx_messages(GM_ASCM_VOLT_PEDAL_CAR) for address, _ in messages} - {0x201}

    for index, fingerprint in enumerate(FINGERPRINTS[CAR.CHEVROLET_VOLT]):
      self.assertTrue(addresses <= fingerprint.keys(), index)
      self.assertEqual(6, fingerprint[0xF1], index)


class TestGmSafetyParams(unittest.TestCase):
  def test_car_code_params(self):
    produced = car_code_params()

    self.assertEqual(set(GM_FLAG_COMBOS), produced)

  @mock.patch("openpilot.selfdrive.car.gm.interface.Params")
  def test_release_car_params(self, params):
    params.return_value.get_bool.return_value = True

    produced = car_code_params()

    self.assertEqual(set(GM_FLAG_COMBOS) - GM_HELD_OUT_COMBOS, produced)


if __name__ == "__main__":
  unittest.main()
