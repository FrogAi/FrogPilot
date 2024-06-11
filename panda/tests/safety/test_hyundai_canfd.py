#!/usr/bin/env python3
from parameterized import parameterized_class
import numpy as np
import unittest
from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.hyundai.carcontroller import CarController, get_safety_CP
from openpilot.selfdrive.car.hyundai.carstate import CarState
from openpilot.selfdrive.car.hyundai.interface import CarInterface
from openpilot.selfdrive.car.hyundai.values import CAR, CarControllerParams
from openpilot.selfdrive.car.lateral import get_max_angle_delta_vm, get_max_angle_vm
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda import Panda
from panda.tests.libpanda import libpanda_py
import panda.tests.safety.common as common
from panda.tests.safety.common import CANPackerPanda, VEHICLE_SPEED_FACTOR
from panda.tests.safety.hyundai_common import Buttons, HyundaiButtonBase, HyundaiLongitudinalBase

# the safety limits with the speed it measured, less this
ANGLE_SPEED_FUDGE = 0.99  # m/s


# the parts that don't depend on how the car is steered
class TestHyundaiCanfdCommonBase(HyundaiButtonBase, common.PandaCarSafetyTest):

  TX_MSGS = [[0x50, 0], [0x1CF, 1], [0x2A4, 0]]
  STANDSTILL_THRESHOLD = 12  # 0.375 kph
  FWD_BLACKLISTED_ADDRS = {2: [0x50, 0x2a4]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  PT_BUS = 0
  SCC_BUS = 2
  GAS_MSG = ("", "")
  BUTTONS_TX_BUS = 1

  def _speed_msg(self, speed):
    values = {f"WHL_Spd{pos}Val": speed * 0.03125 for pos in ["FL", "FR", "RL", "RR"]}
    return self.packer.make_can_msg_panda("WHEEL_SPEEDS", self.PT_BUS, values)

  def _user_brake_msg(self, brake):
    values = {"DriverBraking": brake}
    return self.packer.make_can_msg_panda("TCS", self.PT_BUS, values)

  def _user_gas_msg(self, gas):
    values = {self.GAS_MSG[1]: gas}
    return self.packer.make_can_msg_panda(self.GAS_MSG[0], self.PT_BUS, values)

  def _pcm_status_msg(self, enable):
    values = {"ACCMode": 1 if enable else 0}
    return self.packer.make_can_msg_panda("SCC_CONTROL", self.SCC_BUS, values)

  def _button_msg(self, buttons, main_button=0, bus=None):
    if bus is None:
      bus = self.PT_BUS
    values = {
      "CRUISE_BUTTONS": buttons,
      "ADAPTIVE_CRUISE_MAIN_BTN": main_button,
    }
    return self.packer.make_can_msg_panda("CRUISE_BUTTONS", bus, values)

  def test_other_gas_msgs_ignored(self):
    # another powertrain's gas message seen first, valid or all zero, must not take the RX check
    for msg, addr, sig in (("ACCELERATOR", 0x35, "ACCELERATOR_PEDAL"), ("ACCELERATOR_ALT", 0x105, "ACCELERATOR_PEDAL"),
                           ("ACCELERATOR_BRAKE_ALT", 0x100, "ACCELERATOR_PEDAL_PRESSED")):
      if msg != self.GAS_MSG[0]:
        for frame, other in (("valid", self.packer.make_can_msg_panda(msg, self.PT_BUS, {sig: 1})),
                             ("zeros", common.make_msg(self.PT_BUS, addr, 32))):
          with self.subTest(msg=msg, frame=frame):
            self._reset_safety_hooks()
            self.assertTrue(self._rx(other))
            self.assertFalse(self.safety.get_gas_pressed_prev())

            self.assertTrue(self._rx(self._user_gas_msg(1)))
            self.assertTrue(self.safety.get_gas_pressed_prev())

            # nor clear the gas pedal
            self.assertTrue(self._rx(common.make_msg(self.PT_BUS, addr, 32)))
            self.assertTrue(self.safety.get_gas_pressed_prev())

  def test_required_msgs(self):
    param = self.safety.get_current_safety_param() & ~(Panda.FLAG_HYUNDAI_EV_GAS | Panda.FLAG_HYUNDAI_HYBRID_GAS)
    msgs = [self._button_msg(0), self._speed_msg(0), self.packer.make_can_msg_panda("MDPS", self.PT_BUS, {}), self._user_brake_msg(False)]
    if not param & Panda.FLAG_HYUNDAI_LONG:
      msgs.append(self._pcm_status_msg(False))

    for gas_msg, flag in (("ACCELERATOR", Panda.FLAG_HYUNDAI_EV_GAS), ("ACCELERATOR_ALT", Panda.FLAG_HYUNDAI_HYBRID_GAS), ("ACCELERATOR_BRAKE_ALT", 0)):
      with self.subTest(gas_msg=gas_msg):
        self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, param | flag)
        self._check_required_msgs([*msgs, self.packer.make_can_msg_panda(gas_msg, self.PT_BUS, {})])

  def test_buttons_tx_msg(self):
    # only HDA2 cars without CRUISE_BUTTONS send the alt buttons message
    param = self.safety.get_current_safety_param()
    alt_buttons = bool(param & Panda.FLAG_HYUNDAI_CANFD_HDA2 and param & Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS)
    self.safety.set_controls_allowed(True)
    for msg, allowed in (("CRUISE_BUTTONS", not alt_buttons), ("CRUISE_BUTTONS_ALT", alt_buttons)):
      self.assertEqual(allowed, self._tx(self.packer.make_can_msg_panda(msg, self.BUTTONS_TX_BUS, {"CRUISE_BUTTONS": Buttons.RESUME})))

  def test_ccnc_tx(self):
    # the ccNC messages are only allowed with CANFD_CCNC, also without controls allowed
    ccnc = bool(self.safety.get_current_safety_param() & Panda.FLAG_HYUNDAI_CANFD_CCNC)
    for msg, bus in (("CCNC_0x161", 0), ("CCNC_0x162", 0), ("MDPS", 2)):
      for controls_allowed in (True, False):
        self.safety.set_controls_allowed(controls_allowed)
        self.assertEqual(ccnc, self._tx(self.packer.make_can_msg_panda(msg, bus, {})))

  def test_lfa_alt_tx(self):
    # the angle straight to the MDPS is only allowed with both flags, even when it's off
    param = self.safety.get_current_safety_param()
    lfa_alt = bool(param & Panda.FLAG_HYUNDAI_CANFD_ANGLE_STEERING and param & Panda.FLAG_HYUNDAI_CANFD_CCNC)
    self.safety.set_desired_angle_last(1)
    for bus in range(3):
      msg = self.packer.make_can_msg_panda("LFA_ALT", bus, {"ADAS_ActvACILvl2Sta": 1})
      self.assertEqual(lfa_alt and bus == 0, self._tx(msg))
    # a blocked one is not where the next angle starts from
    if not lfa_alt:
      self.assertEqual(1, self.safety.get_desired_angle_last())

  def test_vehicle_moving_any_wheel(self):
    # one wheel just past standstill is moving
    for wheel in ("FL", "FR", "RL", "RR"):
      self._rx(self._speed_msg(0))
      self.assertFalse(self.safety.get_vehicle_moving())
      values = {f"WHL_Spd{wheel}Val": (self.STANDSTILL_THRESHOLD + 1) * 0.03125}
      self.assertTrue(self._rx(self.packer.make_can_msg_panda("WHEEL_SPEEDS", self.PT_BUS, values)))
      self.assertTrue(self.safety.get_vehicle_moving(), wheel)


class TestHyundaiCanfdBase(TestHyundaiCanfdCommonBase, common.DriverTorqueSteeringSafetyTest, common.SteerRequestCutSafetyTest):

  MAX_RATE_UP = 2
  MAX_RATE_DOWN = 3
  MAX_TORQUE = 270

  MAX_RT_DELTA = 112
  RT_INTERVAL = 250000

  DRIVER_TORQUE_ALLOWANCE = 250
  DRIVER_TORQUE_FACTOR = 2

  # Safety around steering req bit
  MIN_VALID_STEERING_FRAMES = 89
  MAX_INVALID_STEERING_FRAMES = 2
  MIN_VALID_STEERING_RT_INTERVAL = 810000  # a ~10% buffer, can send steer up to 110Hz

  STEER_BUS = 0
  STEER_MSG = ""

  @classmethod
  def setUpClass(cls):
    super().setUpClass()
    if cls.__name__ == "TestHyundaiCanfdBase":
      cls.packer = None
      cls.safety = None
      raise unittest.SkipTest

  def _torque_driver_msg(self, torque):
    values = {"STEERING_COL_TORQUE": torque}
    return self.packer.make_can_msg_panda("MDPS", self.PT_BUS, values)

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"TORQUE_REQUEST": torque, "STEER_REQ": steer_req}
    return self.packer.make_can_msg_panda(self.STEER_MSG, self.STEER_BUS, values)

  # FrogPilot variables
  def test_taco_torque_hack_speed(self):
    comma_param = self.safety.get_current_safety_param() & ~Panda.FLAG_HYUNDAI_CANFD_TACO_TORQUE_HACK
    taco_param = comma_param | Panda.FLAG_HYUNDAI_CANFD_TACO_TORQUE_HACK

    # the cars with the alt limits don't have the setting
    if comma_param & Panda.FLAG_HYUNDAI_ALT_LIMITS_2:
      cases = [(comma_param, 1500, 170, 2), (comma_param, 1501, 170, 2)]
    else:
      cases = [(comma_param, 1500, 270, 2), (comma_param, 1501, 270, 2), (taco_param, 1500, 384, 10), (taco_param, 1501, 330, 2)]

    # one wheel a little faster than the rest puts the average just below 13 m/s, then just above it
    for fast_wheel in ("FL", "FR", "RL", "RR"):
      for param, wheel_speed, max_torque, max_rate_up in cases:
        values = {f"WHL_Spd{wheel}Val": 1496 * 0.03125 for wheel in ("FL", "FR", "RL", "RR")}
        values[f"WHL_Spd{fast_wheel}Val"] = wheel_speed * 0.03125

        self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, param)
        self.safety.set_controls_allowed(True)
        self._rx(self.packer.make_can_msg_panda("WHEEL_SPEEDS", self.PT_BUS, values))

        for torque_last, torque, allowed in ((max_torque, max_torque, True), (max_torque, max_torque + 1, False),
                                             (0, max_rate_up, True), (0, max_rate_up + 1, False)):
          self._set_prev_torque(torque_last)
          self.assertEqual(allowed, self._tx(TestHyundaiCanfdBase._torque_cmd_msg(self, torque)), (fast_wheel, param, wheel_speed, torque))


class TestHyundaiCanfdHDA1Base(TestHyundaiCanfdBase):

  TX_MSGS = [[0x12A, 0], [0x1A0, 1], [0x1CF, 0], [0x1E0, 0]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x12A,)}  # LFA
  FWD_BLACKLISTED_ADDRS = {2: [0x12A, 0x1E0]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  STEER_MSG = "LFA"
  BUTTONS_TX_BUS = 2
  SAFETY_PARAM: int

  @classmethod
  def setUpClass(cls):
    super().setUpClass()
    if cls.__name__ in ("TestHyundaiCanfdHDA1", "TestHyundaiCanfdHDA1AltButtons", "TestHyundaiCanfdHDA1Ccnc", "TestHyundaiCanfdHDA1CcncAltButtons"):
      cls.packer = None
      cls.safety = None
      raise unittest.SkipTest

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, self.SAFETY_PARAM)
    self.safety.init_tests()


@parameterized_class([
  # Radar SCC
  {"GAS_MSG": ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED"), "SCC_BUS": 0, "SAFETY_PARAM": 0},
  {"GAS_MSG": ("ACCELERATOR", "ACCELERATOR_PEDAL"), "SCC_BUS": 0, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_EV_GAS},
  {"GAS_MSG": ("ACCELERATOR_ALT", "ACCELERATOR_PEDAL"), "SCC_BUS": 0, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_HYBRID_GAS},
  # Camera SCC
  {"GAS_MSG": ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_CAMERA_SCC},
  {"GAS_MSG": ("ACCELERATOR", "ACCELERATOR_PEDAL"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_EV_GAS | Panda.FLAG_HYUNDAI_CAMERA_SCC},
  {"GAS_MSG": ("ACCELERATOR_ALT", "ACCELERATOR_PEDAL"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_HYBRID_GAS | Panda.FLAG_HYUNDAI_CAMERA_SCC},
])
class TestHyundaiCanfdHDA1(TestHyundaiCanfdHDA1Base):
  pass


class TestHyundaiCanfdAltButtonsBase(TestHyundaiCanfdCommonBase):

  def _button_msg(self, buttons, main_button=0, bus=1):
    values = {
      "CRUISE_BUTTONS": buttons,
      "ADAPTIVE_CRUISE_MAIN_BTN": main_button,
    }
    return self.packer.make_can_msg_panda("CRUISE_BUTTONS_ALT", self.PT_BUS, values)

  def _acc_cancel_msg(self, cancel, accel_raw=0, accel_val=0):
    values = {"ACCMode": 4 if cancel else 0, "aReqRaw": accel_raw, "aReqValue": accel_val}
    return self.packer.make_can_msg_panda("SCC_CONTROL", self.PT_BUS, values)

  def test_button_sends(self):
    """
      No button send allowed with alt buttons.
    """
    for enabled in (True, False):
      for btn in range(8):
        self.safety.set_controls_allowed(enabled)
        self.assertFalse(self._tx(self._button_msg(btn)))

  def test_acc_cancel(self):
    # FIXME: the CANFD_ALT_BUTTONS cars are the only ones that use SCC_CONTROL to cancel, why can't we use buttons?
    for enabled in (True, False):
      self.safety.set_controls_allowed(enabled)
      self.assertTrue(self._tx(self._acc_cancel_msg(True)))
      self.assertFalse(self._tx(self._acc_cancel_msg(True, accel_raw=1)))
      self.assertFalse(self._tx(self._acc_cancel_msg(True, accel_val=1)))
      self.assertFalse(self._tx(self._acc_cancel_msg(False)))


class TestHyundaiCanfdHDA1AltButtonsBase(TestHyundaiCanfdAltButtonsBase, TestHyundaiCanfdHDA1Base):

  SAFETY_PARAM: int

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS | self.SAFETY_PARAM)
    self.safety.init_tests()


@parameterized_class([
  # Radar SCC
  {"GAS_MSG": ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED"), "SCC_BUS": 0, "SAFETY_PARAM": 0},
  {"GAS_MSG": ("ACCELERATOR", "ACCELERATOR_PEDAL"), "SCC_BUS": 0, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_EV_GAS},
  {"GAS_MSG": ("ACCELERATOR_ALT", "ACCELERATOR_PEDAL"), "SCC_BUS": 0, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_HYBRID_GAS},
  # Camera SCC
  {"GAS_MSG": ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_CAMERA_SCC},
  {"GAS_MSG": ("ACCELERATOR", "ACCELERATOR_PEDAL"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_EV_GAS | Panda.FLAG_HYUNDAI_CAMERA_SCC},
  {"GAS_MSG": ("ACCELERATOR_ALT", "ACCELERATOR_PEDAL"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_HYBRID_GAS | Panda.FLAG_HYUNDAI_CAMERA_SCC},
])
class TestHyundaiCanfdHDA1AltButtons(TestHyundaiCanfdHDA1AltButtonsBase):
  pass


# e.g. the 2022-24 Hyundai Tucson built in Alabama
class TestHyundaiCanfdHDA1AltLimits2(TestHyundaiCanfdHDA1AltButtonsBase):

  GAS_MSG = ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED")
  SAFETY_PARAM = Panda.FLAG_HYUNDAI_CAMERA_SCC | Panda.FLAG_HYUNDAI_ALT_LIMITS_2

  MAX_RATE_DOWN = 2
  MAX_TORQUE = 170


CCNC_GAS_COMBOS = [
  {"GAS_MSG": ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_CAMERA_SCC},
  {"GAS_MSG": ("ACCELERATOR", "ACCELERATOR_PEDAL"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_EV_GAS | Panda.FLAG_HYUNDAI_CAMERA_SCC},
  {"GAS_MSG": ("ACCELERATOR_ALT", "ACCELERATOR_PEDAL"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_HYBRID_GAS | Panda.FLAG_HYUNDAI_CAMERA_SCC},
]


# ccNC with LFA steering, e.g. the 2024 Hyundai Sonata without HDA II: camera SCC,
# the camera's cluster HUD and the MDPS status it receives are replaced
class TestHyundaiCanfdHDA1CcncBase(TestHyundaiCanfdHDA1Base):

  TX_MSGS = [[0x12A, 0], [0x1A0, 0], [0x1CF, 2], [0x1E0, 0], [0x161, 0], [0x162, 0], [0xEA, 2]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x12A, 0x1E0, 0x161, 0x162), 2: (0xEA,)}  # LFA, LFAHDA_CLUSTER, CCNC HUD, MDPS
  FWD_BLACKLISTED_ADDRS = {2: [0x12A, 0x1E0, 0x161, 0x162], 0: [0xEA]}

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_CCNC | self.SAFETY_PARAM)
    self.safety.init_tests()

  def test_adrv_0x160_not_allowed(self):
    self.assertFalse(self._tx(common.make_msg(0, 0x160, 16)))

  def test_other_setups(self):
    # openpilot's gas and brake, radar SCC, and HDA2 keep their own messages with the flag on
    for param in (Panda.FLAG_HYUNDAI_CAMERA_SCC | Panda.FLAG_HYUNDAI_LONG, 0, Panda.FLAG_HYUNDAI_CAMERA_SCC | Panda.FLAG_HYUNDAI_CANFD_HDA2):
      self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_CCNC | param)
      self.safety.init_tests()
      for bus, addr, length in ((0, 0x161, 32), (0, 0x162, 32), (2, 0xEA, 24)):
        self.assertFalse(self._tx(common.make_msg(bus, addr, length)))
        self.assertNotEqual(-1, self.safety.safety_fwd_hook(2 - bus, addr))
        self._rx(common.make_msg(bus, addr, length))
        self.assertFalse(self.safety.get_relay_malfunction())


@parameterized_class(CCNC_GAS_COMBOS)
class TestHyundaiCanfdHDA1Ccnc(TestHyundaiCanfdHDA1CcncBase):
  pass


# the same without CRUISE_BUTTONS
@parameterized_class(CCNC_GAS_COMBOS)
class TestHyundaiCanfdHDA1CcncAltButtons(TestHyundaiCanfdHDA1CcncBase, TestHyundaiCanfdHDA1AltButtonsBase):

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS | Panda.FLAG_HYUNDAI_CANFD_CCNC | self.SAFETY_PARAM)
    self.safety.init_tests()


class TestHyundaiCanfdHDA2EV(TestHyundaiCanfdBase):

  TX_MSGS = [[0x50, 0], [0x1CF, 1], [0x2A4, 0]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x50,)}  # LKAS
  FWD_BLACKLISTED_ADDRS = {2: [0x50, 0x2a4]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  PT_BUS = 1
  SCC_BUS = 1
  STEER_MSG = "LKAS"
  GAS_MSG = ("ACCELERATOR", "ACCELERATOR_PEDAL")

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_HDA2 | Panda.FLAG_HYUNDAI_EV_GAS)
    self.safety.init_tests()


# TODO: Handle ICE and HEV configurations once we see cars that use the new messages
class TestHyundaiCanfdHDA2EVAltSteering(TestHyundaiCanfdBase):

  TX_MSGS = [[0x110, 0], [0x1CF, 1], [0x362, 0]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x110,)}  # LKAS_ALT
  FWD_BLACKLISTED_ADDRS = {2: [0x110, 0x362]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  PT_BUS = 1
  SCC_BUS = 1
  STEER_MSG = "LKAS_ALT"
  GAS_MSG = ("ACCELERATOR", "ACCELERATOR_PEDAL")

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_HDA2 | Panda.FLAG_HYUNDAI_EV_GAS |
                                 Panda.FLAG_HYUNDAI_CANFD_HDA2_ALT_STEERING)
    self.safety.init_tests()


HDA2_GAS_COMBOS = [
  {"GAS_MSG": ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED"), "SAFETY_PARAM": 0},
  {"GAS_MSG": ("ACCELERATOR", "ACCELERATOR_PEDAL"), "SAFETY_PARAM": Panda.FLAG_HYUNDAI_EV_GAS},
  {"GAS_MSG": ("ACCELERATOR_ALT", "ACCELERATOR_PEDAL"), "SAFETY_PARAM": Panda.FLAG_HYUNDAI_HYBRID_GAS},
]


# HDA2 without CRUISE_BUTTONS, e.g. the 2025 Kia Carnival
class TestHyundaiCanfdHDA2AltButtonsBase(TestHyundaiCanfdBase):

  SAFETY_PARAM: int

  @classmethod
  def setUpClass(cls):
    super().setUpClass()
    if cls.__name__ in ("TestHyundaiCanfdHDA2AltButtons", "TestHyundaiCanfdHDA2AltButtonsAltSteering"):
      cls.packer = None
      cls.safety = None
      raise unittest.SkipTest

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_HDA2 | Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS | self.SAFETY_PARAM)
    self.safety.init_tests()

  def _button_msg(self, buttons, main_button=0, bus=None):
    if bus is None:
      bus = self.PT_BUS
    values = {
      "CRUISE_BUTTONS": buttons,
      "ADAPTIVE_CRUISE_MAIN_BTN": main_button,
    }
    return self.packer.make_can_msg_panda("CRUISE_BUTTONS_ALT", bus, values)

  def test_button_send_values(self):
    # cancel only while cruise is engaged, resume only while controls are allowed, and no other value
    for cruise_engaged in (True, False):
      self._rx(self._pcm_status_msg(cruise_engaged))
      for controls_allowed in (True, False):
        self.safety.set_controls_allowed(controls_allowed)
        allowed = {btn for btn in range(8) if self._tx(self._button_msg(btn, bus=self.BUTTONS_TX_BUS))}
        expected = set()
        if cruise_engaged:
          expected.add(Buttons.CANCEL)
        if controls_allowed:
          expected.add(Buttons.RESUME)
        self.assertEqual(expected, allowed)


@parameterized_class(HDA2_GAS_COMBOS)
class TestHyundaiCanfdHDA2AltButtons(TestHyundaiCanfdHDA2AltButtonsBase, TestHyundaiCanfdHDA2EV):

  TX_MSGS = [[0x50, 0], [0x1AA, 1], [0x2A4, 0]]


@parameterized_class(HDA2_GAS_COMBOS)
class TestHyundaiCanfdHDA2AltButtonsAltSteering(TestHyundaiCanfdHDA2AltButtonsBase, TestHyundaiCanfdHDA2EVAltSteering):

  TX_MSGS = [[0x110, 0], [0x1AA, 1], [0x362, 0]]

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_HDA2 | Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS |
                                 Panda.FLAG_HYUNDAI_CANFD_HDA2_ALT_STEERING | self.SAFETY_PARAM)
    self.safety.init_tests()


# steering with an angle instead of a torque
class TestHyundaiCanfdAngleSteeringBase(TestHyundaiCanfdCommonBase, common.AngleSteeringSafetyTest):

  SAFETY_PARAM: int

  ANGLE_ACTIVE_MAX = 0
  ANGLE_ACTIVE_SIGNAL = ""
  BLOCKED_VALUES: tuple[dict[str, float], ...]
  STEER_CAR: CAR
  STEER_MSG = ""

  DEG_TO_CAN = 10

  LATERAL_FREQUENCY = 100

  cnt_angle_cmd = 0

  @classmethod
  def setUpClass(cls):
    super().setUpClass()
    if cls.__name__ in ("TestHyundaiCanfdHDA1CcncAngle", "TestHyundaiCanfdHDA1CcncAngleAltButtons", "TestHyundaiCanfdHDA2Angle"):
      cls.packer = None
      cls.safety = None
      raise unittest.SkipTest

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.VM = VehicleModel(get_safety_CP())
    self.params = CarControllerParams(get_safety_CP())

  def _get_steer_cmd_angle_max(self, speed):
    return min(get_max_angle_vm(max(speed, 1), self.VM, self.params), self.STEER_ANGLE_MAX)

  def _increment_timer(self):
    self.safety.set_timer(self.cnt_angle_cmd * int(1e6 / self.LATERAL_FREQUENCY))
    self.__class__.cnt_angle_cmd += 1

  def _angle_cmd_msg(self, angle, enabled, increment_timer=True, **values):
    values = {
      "ADAS_StrAnglReqVal": angle,
      self.ANGLE_ACTIVE_SIGNAL: 2 if enabled else 1,
      "ADAS_ACIAnglTqRedcGainVal": 1 if enabled else 0,
      **values,
    }
    if increment_timer:
      self._increment_timer()
    return self.packer.make_can_msg_panda(self.STEER_MSG, 0, values)

  def _angle_meas_msg(self, angle):
    return self.packer.make_can_msg_panda("MDPS", self.PT_BUS, {"STEERING_ANGLE_2": -angle})

  def _speed_msg(self, speed):
    return super()._speed_msg(speed * 3.6 / 0.03125)

  def _vehicle_moving_msg(self, speed):
    # in raw units, like the threshold
    return super()._speed_msg(speed)

  def _reset_limit_speed(self, speed):
    self._reset_speed_measurement(speed)
    measured_speed = self.safety.get_vehicle_speed_min() / VEHICLE_SPEED_FACTOR
    # the wheel speeds come in steps of 0.03125 km/h
    self.assertAlmostEqual(speed, measured_speed, delta=0.01)
    return max(measured_speed - ANGLE_SPEED_FUDGE, 1)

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

  def test_angle_cmd_past_max(self):
    # the wheel can turn past the most the command holds, which is then sent while not steering
    for sign in (-1, 1):
      self._reset_angle_measurement(sign * 300)
      for angle, allowed in ((self.STEER_ANGLE_MAX, True), (self.STEER_ANGLE_MAX + 0.2, False), (300, False)):
        self.assertEqual(allowed, self._tx(self._angle_cmd_msg(sign * angle, False)), (sign, angle))

  def test_angle_active(self):
    # only off and on are allowed, the other values are neither
    for controls_allowed in (False, True):
      self.safety.set_controls_allowed(controls_allowed)
      for active in range(self.ANGLE_ACTIVE_MAX + 1):
        should_tx = active == 1 or (active == 2 and controls_allowed)
        self.assertEqual(should_tx, self._tx(self._angle_cmd_msg(0, False, **{self.ANGLE_ACTIVE_SIGNAL: active})), (controls_allowed, active))

  def test_torque_reduction_gain(self):
    # above 250 is reserved, and it's 0 while not steering
    self.safety.set_controls_allowed(True)
    for enabled in (False, True):
      for gain in range(256):
        should_tx = gain <= (250 if enabled else 0)
        self.assertEqual(should_tx, self._tx(self._angle_cmd_msg(0, enabled, ADAS_ACIAnglTqRedcGainVal=gain * 0.004)), (enabled, gain))

  def test_blocked_cmd_resets_angle(self):
    # after a blocked command, the next one starts from the wheel's angle and from neither the blocked nor the last allowed one
    self.safety.set_controls_allowed(True)
    self._reset_speed_measurement(20)
    for values in ({"ADAS_ACIAnglTqRedcGainVal": 251 * 0.004}, {self.ANGLE_ACTIVE_SIGNAL: 3}, *self.BLOCKED_VALUES):
      for angle, allowed in ((0, False), (10, False), (20, True)):
        with self.subTest(values=values, angle=angle):
          self._reset_angle_measurement(0)
          self.assertTrue(self._tx(self._angle_cmd_msg(0, False)))

          self._reset_angle_measurement(20)
          self.assertFalse(self._tx(self._angle_cmd_msg(10, True, **values)))
          self.assertEqual(allowed, self._tx(self._angle_cmd_msg(angle, True)))

  def test_speeding_up_in_turn(self):
    # the limits shrink with speed. openpilot's own command has to follow them, here as a quick car speeds up with the wheel at the limit
    fingerprint = gen_empty_fingerprint()
    if self.STEER_MSG == "LKAS_ALT":
      fingerprint[2][0x110] = 32
    CP = CarInterface.get_params(self.STEER_CAR, fingerprint, [], False, False)
    packer = CANPacker("hyundai_canfd")

    CC = car.CarControl.new_message(enabled=True, latActive=True)
    CC.actuators.steeringAngleDeg = 1000.
    CC = CC.as_reader()

    self.safety.set_controls_allowed(True)
    for start_speed in (5, 7, 10, 20):
      accel, angle, speed = 0., 0., start_speed
      self._reset_angle_measurement(0)
      self._reset_speed_measurement(speed)
      CI = CarInterface(CP, CarController, CarState)

      # the wheel reaches the limit in the first 2 s, then the car takes 0.3 s to get to 6 m/s^2
      for frame in range(500):
        if frame >= 200:
          accel = min(accel + 6. * DT_CTRL / 0.3, 6.)
        speed += accel * DT_CTRL

        wheel_speeds = {f"WHL_Spd{pos}Val": speed * 3.6 for pos in ("FL", "FR", "RL", "RR")}
        CI.update(CC, [can_list_to_can_capnp([packer.make_can_msg("WHEEL_SPEEDS", self.PT_BUS, wheel_speeds),
                                              packer.make_can_msg("MDPS", self.PT_BUS, {"STEERING_ANGLE_2": -angle, "STEERING_COL_TORQUE": 0})])])
        self._rx(self._speed_msg(speed))
        self._rx(self._angle_meas_msg(angle))

        self._increment_timer()
        actuators, can_sends = CI.apply(CC, 0)
        for addr, _, dat, bus in can_sends:
          self.assertTrue(self._tx(libpanda_py.make_CANPacket(addr, bus, dat)), (start_speed, frame, speed, hex(addr)))

        # the limit is what holds the command
        angle = actuators.steeringAngleDeg
        if frame == 199:
          self.assertAlmostEqual(angle, self._get_steer_cmd_angle_max(CI.CS.out.vEgoRaw), delta=0.1)


# ccNC with an angle straight to the MDPS, e.g. the 2024 Hyundai Santa Fe without HDA II
class TestHyundaiCanfdHDA1CcncAngleBase(TestHyundaiCanfdAngleSteeringBase):

  TX_MSGS = [[0xCB, 0], [0x1A0, 0], [0x1CF, 2], [0x161, 0], [0x162, 0], [0xEA, 2]]
  RELAY_MALFUNCTION_ADDRS = {0: (0xCB, 0x161, 0x162), 2: (0xEA,)}  # LFA_ALT, CCNC HUD, MDPS
  FWD_BLACKLISTED_ADDRS = {2: [0xCB, 0x161, 0x162], 0: [0xEA]}

  BUTTONS_TX_BUS = 2

  ANGLE_ACTIVE_MAX = 15
  ANGLE_ACTIVE_SIGNAL = "ADAS_ActvACILvl2Sta"
  BLOCKED_VALUES = ({"ADAS_ActvACISta": 2}, {"FCA_ESA_ActvSta": 1}, {"FCA_ESA_TqBstGainVal": 0.004})
  STEER_ANGLE_MAX = 119.9
  STEER_CAR = CAR.HYUNDAI_SANTA_FE_HEV_5TH_GEN
  STEER_MSG = "LFA_ALT"

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_CCNC | Panda.FLAG_HYUNDAI_CANFD_ANGLE_STEERING | self.SAFETY_PARAM)
    self.safety.init_tests()

  def test_max_angle(self):
    # at low speeds, the lateral accel limit alone allows more than the command may hold
    self.safety.set_controls_allowed(True)
    self._reset_speed_measurement(5)
    for sign in (-1, 1):
      self._set_prev_desired_angle(sign * self.STEER_ANGLE_MAX)
      for angle, allowed in ((self.STEER_ANGLE_MAX, True), (self.STEER_ANGLE_MAX + 0.1, False)):
        self.assertEqual(allowed, self._tx(self._angle_cmd_msg(sign * angle, True)), (sign, angle))

  def test_other_steering(self):
    # neither the other angle interface nor FCA's emergency steering, with openpilot's angle on or off
    self.safety.set_controls_allowed(True)
    for enabled in (False, True):
      self.assertTrue(self._tx(self._angle_cmd_msg(0, enabled)))
      for signal, scale, count in (("ADAS_ActvACISta", 1, 16), ("FCA_ESA_ActvSta", 1, 4), ("FCA_ESA_TqBstGainVal", 0.004, 256)):
        for value in range(1, count):
          self.assertFalse(self._tx(self._angle_cmd_msg(0, enabled, **{signal: value * scale})), (enabled, signal, value))

  def test_camera_lfa(self):
    # the camera's own messages go through, with its hands-off warnings, so openpilot can't send them
    for msg, values in (("LFA", {"TORQUE_REQUEST": 0}), ("LFAHDA_CLUSTER", {})):
      for controls_allowed in (True, False):
        self.safety.set_controls_allowed(controls_allowed)
        self.assertFalse(self._tx(self.packer.make_can_msg_panda(msg, 0, values)))


@parameterized_class(CCNC_GAS_COMBOS)
class TestHyundaiCanfdHDA1CcncAngle(TestHyundaiCanfdHDA1CcncAngleBase):
  pass


# the same without CRUISE_BUTTONS
@parameterized_class(CCNC_GAS_COMBOS)
class TestHyundaiCanfdHDA1CcncAngleAltButtons(TestHyundaiCanfdAltButtonsBase, TestHyundaiCanfdHDA1CcncAngleBase):

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS | Panda.FLAG_HYUNDAI_CANFD_CCNC |
                                 Panda.FLAG_HYUNDAI_CANFD_ANGLE_STEERING | self.SAFETY_PARAM)
    self.safety.init_tests()


# HDA2 with an angle instead of a torque, e.g. the 2025 Genesis GV80
@parameterized_class(HDA2_GAS_COMBOS)
class TestHyundaiCanfdHDA2Angle(TestHyundaiCanfdAngleSteeringBase):

  TX_MSGS = [[0x110, 0], [0x1CF, 1], [0x362, 0]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x110,)}  # LKAS_ALT
  FWD_BLACKLISTED_ADDRS = {2: [0x110, 0x362]}

  PT_BUS = 1
  SCC_BUS = 1

  ANGLE_ACTIVE_MAX = 3
  ANGLE_ACTIVE_SIGNAL = "LKAS_ANGLE_ACTIVE"
  BLOCKED_VALUES = ({"STEER_REQ": 1}, {"TORQUE_REQUEST": 1})
  STEER_ANGLE_MAX = 176.7
  STEER_CAR = CAR.GENESIS_GV80_2025
  STEER_MSG = "LKAS_ALT"

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_HDA2 | Panda.FLAG_HYUNDAI_CANFD_HDA2_ALT_STEERING |
                                 Panda.FLAG_HYUNDAI_CANFD_ANGLE_STEERING | self.SAFETY_PARAM)
    self.safety.init_tests()

  def _angle_cmd_msg(self, angle, enabled, increment_timer=True, **values):
    return super()._angle_cmd_msg(angle, enabled, increment_timer, **{"TORQUE_REQUEST": 0, **values})

  def test_no_torque_cmd(self):
    self.safety.set_controls_allowed(True)
    for enabled in (False, True):
      for torque in (-1024, -1, 0, 1, 1023):
        for steer_req in (0, 1):
          should_tx = torque == 0 and not steer_req
          msg = self._angle_cmd_msg(0, enabled, TORQUE_REQUEST=torque, STEER_REQ=steer_req)
          self.assertEqual(should_tx, self._tx(msg), (enabled, torque, steer_req))


class TestHyundaiCanfdHDA2LongEV(HyundaiLongitudinalBase, TestHyundaiCanfdHDA2EV):

  TX_MSGS = [[0x50, 0], [0x1CF, 1], [0x2A4, 0], [0x51, 0], [0x730, 1], [0x12a, 1], [0x160, 1],
             [0x1e0, 1], [0x1a0, 1], [0x1ea, 1], [0x200, 1], [0x345, 1], [0x1da, 1]]

  RELAY_MALFUNCTION_ADDRS = {0: (0x50,), 1: (0x1a0,)}  # LKAS, SCC_CONTROL

  DISABLED_ECU_UDS_MSG = (0x730, 1)
  DISABLED_ECU_ACTUATION_MSG = (0x1a0, 1)

  STEER_MSG = "LFA"
  GAS_MSG = ("ACCELERATOR", "ACCELERATOR_PEDAL")
  STEER_BUS = 1

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_CANFD_HDA2 | Panda.FLAG_HYUNDAI_LONG | Panda.FLAG_HYUNDAI_EV_GAS)
    self.safety.init_tests()

  def _accel_msg(self, accel, aeb_req=False, aeb_decel=0):
    values = {
      "aReqRaw": accel,
      "aReqValue": accel,
    }
    return self.packer.make_can_msg_panda("SCC_CONTROL", 1, values)


# Only radar SCC cars get the FCA light and tester present
HDA1_RADAR_SCC_LONG = {
  "FWD_BLACKLISTED_ADDRS": {2: [0x12a, 0x1e0, 0x1a0, 0x160]},
  "RELAY_MALFUNCTION_ADDRS": {0: (0x12A, 0x1E0, 0x1a0, 0x160)},  # LFA, LFAHDA_CLUSTER, SCC_CONTROL, ADRV_0x160
  "SCC_BUS": 0,
  "TX_MSGS": [[0x12A, 0], [0x1A0, 0], [0x1CF, 2], [0x1E0, 0], [0x160, 0], [0x7D0, 0]],
}

HDA1_LONG_COMBOS = [
  # Radar SCC
  {"GAS_MSG": ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED"), "SAFETY_PARAM": 0, **HDA1_RADAR_SCC_LONG},
  {"GAS_MSG": ("ACCELERATOR", "ACCELERATOR_PEDAL"), "SAFETY_PARAM": Panda.FLAG_HYUNDAI_EV_GAS, **HDA1_RADAR_SCC_LONG},
  {"GAS_MSG": ("ACCELERATOR_ALT", "ACCELERATOR_PEDAL"), "SAFETY_PARAM": Panda.FLAG_HYUNDAI_HYBRID_GAS, **HDA1_RADAR_SCC_LONG},
  # Camera SCC
  {"GAS_MSG": ("ACCELERATOR_BRAKE_ALT", "ACCELERATOR_PEDAL_PRESSED"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_CAMERA_SCC},
  {"GAS_MSG": ("ACCELERATOR", "ACCELERATOR_PEDAL"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_EV_GAS | Panda.FLAG_HYUNDAI_CAMERA_SCC},
  {"GAS_MSG": ("ACCELERATOR_ALT", "ACCELERATOR_PEDAL"), "SCC_BUS": 2, "SAFETY_PARAM": Panda.FLAG_HYUNDAI_HYBRID_GAS | Panda.FLAG_HYUNDAI_CAMERA_SCC},
]


# Tests HDA1 longitudinal for ICE, hybrid, EV
class TestHyundaiCanfdHDA1LongBase(HyundaiLongitudinalBase, TestHyundaiCanfdHDA1Base):

  FWD_BLACKLISTED_ADDRS = {2: [0x12a, 0x1e0, 0x1a0]}

  RELAY_MALFUNCTION_ADDRS = {0: (0x12A, 0x1a0)}  # LFA, SCC_CONTROL

  DISABLED_ECU_UDS_MSG = (0x7D0, 0)
  DISABLED_ECU_ACTUATION_MSG = (0x1a0, 0)

  @classmethod
  def setUpClass(cls):
    if cls.__name__ == "TestHyundaiCanfdHDA1LongBase":
      cls.safety = None
      raise unittest.SkipTest

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_LONG | self.SAFETY_PARAM)
    self.safety.init_tests()

  def _accel_msg(self, accel, aeb_req=False, aeb_decel=0):
    values = {
      "aReqRaw": accel,
      "aReqValue": accel,
    }
    return self.packer.make_can_msg_panda("SCC_CONTROL", 0, values)

  def test_tester_present_allowed(self, ecu_disable: bool = True):
    super().test_tester_present_allowed(ecu_disable=not self.SAFETY_PARAM & Panda.FLAG_HYUNDAI_CAMERA_SCC)

  def test_accel_signals_checked_independently(self):
    self.safety.set_controls_allowed(True)
    for accel_raw, accel_val in ((0, 0), (0, 5), (5, 0), (0, -5), (-5, 0)):
      msg = self.packer.make_can_msg_panda("SCC_CONTROL", 0, {"aReqRaw": accel_raw, "aReqValue": accel_val})
      self.assertEqual(accel_raw == accel_val, self._tx(msg))

  def test_radar_scc_messages(self):
    radar_scc = not self.SAFETY_PARAM & Panda.FLAG_HYUNDAI_CAMERA_SCC
    self.assertEqual(radar_scc, self._tx(common.make_msg(0, 0x160, 16)))

    # any one bit changed is some other diagnostic command
    tester_present = 0x803E02
    for bit in range(64):
      msg = libpanda_py.make_CANPacket(0x7D0, 0, (tester_present ^ (1 << bit)).to_bytes(8, "little"))
      self.assertFalse(self._tx(msg), f"{bit=}")


@parameterized_class(HDA1_LONG_COMBOS)
class TestHyundaiCanfdHDA1Long(TestHyundaiCanfdHDA1LongBase):
  @classmethod
  def setUpClass(cls):
    if cls.__name__ == "TestHyundaiCanfdHDA1Long":
      cls.safety = None
      raise unittest.SkipTest


@parameterized_class(HDA1_LONG_COMBOS)
class TestHyundaiCanfdHDA1LongAltButtons(TestHyundaiCanfdHDA1LongBase, TestHyundaiCanfdHDA1AltButtonsBase):
  @classmethod
  def setUpClass(cls):
    if cls.__name__ == "TestHyundaiCanfdHDA1LongAltButtons":
      cls.safety = None
      raise unittest.SkipTest

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_canfd")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, Panda.FLAG_HYUNDAI_LONG | Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS | self.SAFETY_PARAM)
    self.safety.init_tests()

  def test_acc_cancel(self):
    # Alt buttons does not use SCC_CONTROL to cancel if longitudinal
    pass


# FrogPilot variables
class TestHyundaiCanfdTacoTorqueHack(TestHyundaiCanfdHDA2EV):
  DRIVER_TORQUE_ALLOWANCE = 350
  MAX_TORQUE = 330
  WHEEL_SPEED = 1498

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_CANFD, self.safety.get_current_safety_param() | Panda.FLAG_HYUNDAI_CANFD_TACO_TORQUE_HACK)
    self.safety.init_tests()

  # the suite's own tests stand still
  def _torque_cmd_msg(self, torque, steer_req=1):
    self._rx(self._speed_msg(self.WHEEL_SPEED))

    return super()._torque_cmd_msg(torque, steer_req)

  # the suite's own test stops one short of the limit
  def test_realtime_limit_reached(self):
    self.safety.set_controls_allowed(True)

    for torque in range(self.MAX_RT_DELTA + 1):
      self.assertTrue(self._tx(self._torque_cmd_msg(torque)))


class TestHyundaiCanfdTacoTorqueHackLowSpeed(TestHyundaiCanfdTacoTorqueHack):
  MAX_RATE_UP = 10
  MAX_RT_DELTA = 375
  MAX_TORQUE = 384
  WHEEL_SPEED = 1497


if __name__ == "__main__":
  unittest.main()
