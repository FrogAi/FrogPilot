#!/usr/bin/env python3
import itertools
import unittest
from collections.abc import Callable

from opendbc.car import create_gas_interceptor_command
from opendbc.car.gm.carcontroller import STANDSTILL_PEDAL
from opendbc.car.gm.fingerprints import FALLBACK_FINGERPRINTS, FINGERPRINTS
from opendbc.car.gm.interface import CarInterface
from opendbc.car.gm.tests.test_gm import VOLT_ASCM_MESSAGES
from opendbc.car.gm.values import CAR, CC_ONLY_CAR, PEDAL_MAX, GMSafetyFlags
from opendbc.car.structs import CarParams
import opendbc.safety.tests.common as common
from opendbc.safety.tests.common import CANPackerSafety
from opendbc.safety.tests.libsafety import libsafety_py


class Buttons:
  UNPRESS = 1
  RES_ACCEL = 2
  DECEL_SET = 3
  CANCEL = 6


class GmLongitudinalBase(common.CarSafetyTest, common.LongitudinalGasBrakeSafetyTest):

  RELAY_MALFUNCTION_ADDRS = {0: (0x180, 0x2CB), 2: (0x184,)}  # ASCMLKASteeringCmd, ASCMGasRegenCmd, PSCMStatus

  MAX_POSSIBLE_BRAKE = 2 ** 12
  MAX_BRAKE = 400

  MAX_POSSIBLE_GAS = 4000  # reasonably excessive limits, not signal max
  MIN_POSSIBLE_GAS = -4000

  PCM_CRUISE = False  # openpilot can control the PCM state if longitudinal

  BRAKE_BUS: int
  packer_chassis: CANPackerSafety
  _button_msg: Callable[..., libsafety_py.CANPacket]

  def _send_brake_msg(self, brake):
    values = {"FrictionBrakeCmd": -brake}
    return self.packer_chassis.make_can_msg_safety("EBCMFrictionBrakeCmd", self.BRAKE_BUS, values)

  def _send_gas_msg(self, gas):
    values = {"GasRegenCmd": gas}
    return self.packer.make_can_msg_safety("ASCMGasRegenCmd", 0, values)

  def test_gas_apply(self):
    # apply bit is only allowed with controls allowed
    values = {"GasRegenCmd": self.INACTIVE_GAS, "GasRegenCmdActive": 1}
    self.assertFalse(self._tx(self.packer.make_can_msg_safety("ASCMGasRegenCmd", 0, values)))

  # override these tests from CarSafetyTest, GM longitudinal uses button enable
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

  def test_cancel_button(self):
    self.safety.set_controls_allowed(1)
    self._rx(self._button_msg(Buttons.CANCEL))
    self.assertFalse(self.safety.get_controls_allowed())


class TestGmSafetyBase(common.CarSafetyTest, common.DriverTorqueSteeringSafetyTest):
  DBC = "gm_global_a_powertrain_generated"
  SAFETY_MODEL = CarParams.SafetyModel.gm

  STANDSTILL_THRESHOLD = 10 * 0.0311
  # Ensures ASCM is off on ASCM cars, and relay is not malfunctioning for camera-ACC cars
  RELAY_MALFUNCTION_ADDRS = {0: (0x180,), 2: (0x184,)}  # ASCMLKASteeringCmd, PSCMStatus
  BUTTONS_BUS = 0  # rx or tx
  BRAKE_BUS = 0  # tx only

  MAX_RATE_UP = 10
  MAX_RATE_DOWN = 15
  MAX_TORQUE_LOOKUP = [0], [300]
  MAX_RT_DELTA = 128
  DRIVER_TORQUE_ALLOWANCE = 65
  DRIVER_TORQUE_FACTOR = 4

  PCM_CRUISE = True  # openpilot is tied to the PCM state if not longitudinal

  EXTRA_SAFETY_PARAM = 0

  def setUp(self):
    super().setUp()
    self.packer_chassis = CANPackerSafety("gm_global_a_chassis")

  def _pcm_status_msg(self, enable):
    if self.PCM_CRUISE:
      values = {"CruiseState": enable}
      return self.packer.make_can_msg_safety("AcceleratorPedal2", 0, values)
    else:
      raise NotImplementedError

  def _speed_msg(self, speed):
    values = {"%sWheelSpd" % s: speed for s in ("RL", "RR")}
    return self.packer.make_can_msg_safety("EBCMWheelSpdRear", 0, values)

  def _user_brake_msg(self, brake):
    # GM safety has a brake threshold of 8
    values = {"BrakePedalPos": 8 if brake else 0}
    return self.packer.make_can_msg_safety("ECMAcceleratorPos", 0, values)

  def _user_gas_msg(self, gas):
    values = {"AcceleratorPedal2": 1 if gas else 0}
    if self.PCM_CRUISE:
      # Fill CruiseState with expected value if the safety mode reads cruise state from gas msg
      values["CruiseState"] = self.safety.get_controls_allowed()
    return self.packer.make_can_msg_safety("AcceleratorPedal2", 0, values)

  def _torque_driver_msg(self, torque):
    # Safety tests assume driver torque is an int, use DBC factor
    values = {"LKADriverAppldTrq": torque * 0.01}
    return self.packer.make_can_msg_safety("PSCMStatus", 0, values)

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"LKASteeringCmd": torque, "LKASteeringCmdActive": steer_req}
    return self.packer.make_can_msg_safety("ASCMLKASteeringCmd", 0, values)

  def _button_msg(self, buttons):
    values = {"ACCButtons": buttons}
    return self.packer.make_can_msg_safety("ASCMSteeringButton", self.BUTTONS_BUS, values)


class TestGmEVSafetyBase(TestGmSafetyBase):
  EXTRA_SAFETY_PARAM = GMSafetyFlags.EV

  # existence of _user_regen_msg adds regen tests
  def _user_regen_msg(self, regen):
    values = {"RegenPaddle": 2 if regen else 0}
    return self.packer.make_can_msg_safety("EBCMRegenPaddle", 0, values)

  def test_regen_braking_bits(self):
    self._test_signal_bits(self._user_regen_msg, self.safety.get_regen_braking_prev, 0)


class TestGmAscmSafety(GmLongitudinalBase, TestGmSafetyBase):
  TX_MSGS = [[0x180, 0], [0x409, 0], [0x40A, 0], [0x2CB, 0], [0x370, 0],  # pt bus
             [0xA1, 1], [0x306, 1], [0x308, 1], [0x310, 1],  # obs bus
             [0x315, 2]]  # ch bus
  FWD_BLACKLISTED_ADDRS: dict[int, list[int]] = {}
  RELAY_MALFUNCTION_ADDRS = {0: (0x180, 0x2CB)}  # ASCMLKASteeringCmd, ASCMGasRegenCmd
  FWD_BUS_LOOKUP: dict[int, int] = {}
  BRAKE_BUS = 2

  MAX_GAS = 1018
  MIN_GAS = -650  # maximum regen
  INACTIVE_GAS = -650

  @property
  def SAFETY_PARAM(self):
    return self.EXTRA_SAFETY_PARAM


class TestGmAscmEVSafety(TestGmAscmSafety, TestGmEVSafetyBase):
  pass


class TestGmCameraSafetyBase(TestGmSafetyBase):
  def _user_brake_msg(self, brake):
    values = {"BrakePressed": brake}
    return self.packer.make_can_msg_safety("ECMEngineStatus", 0, values)


class TestGmCameraSafety(TestGmCameraSafetyBase):
  TX_MSGS = [[0x180, 0],  # pt bus
             [0x184, 2]]  # camera bus
  FWD_BLACKLISTED_ADDRS = {2: [0x180], 0: [0x184]}  # block LKAS message and PSCMStatus
  BUTTONS_BUS = 2  # tx only

  @property
  def SAFETY_PARAM(self):
    return GMSafetyFlags.HW_CAM | self.EXTRA_SAFETY_PARAM

  def test_rx_buttons_do_not_enable(self):
    self._rx(self.packer.make_can_msg_safety("ASCMSteeringButton", 0, {"ACCButtons": Buttons.RES_ACCEL}))
    self.assertFalse(self.safety.get_controls_allowed())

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

  # OPGM variables
  def test_button_buses(self):
    for cruise_on, controls_allowed in itertools.product((False, True), repeat=2):
      self._rx(self._pcm_status_msg(cruise_on))
      self.safety.set_controls_allowed(controls_allowed)

      for bus, button in itertools.product(range(3), range(8)):
        msg = self.packer.make_can_msg_safety("ASCMSteeringButton", bus, {"ACCButtons": button})

        allowed = bus == self.BUTTONS_BUS and button == Buttons.CANCEL and cruise_on
        self.assertEqual(allowed, self._tx(msg), (cruise_on, controls_allowed, bus, button))

  def test_cruise_source(self):
    for name, signal, engages in (("AcceleratorPedal2", "CruiseState", self.PCM_CRUISE), ("ECMEngineStatus", "CruiseActive", not self.PCM_CRUISE)):
      for bus in range(3):
        self._reset_safety_hooks()

        self._rx(self.packer.make_can_msg_safety(name, bus, {signal: 1}))

        self.assertEqual(bus == 0 and engages, self.safety.get_controls_allowed(), (name, bus))

        self.safety.set_controls_allowed(True)

        self._rx(self.packer.make_can_msg_safety(name, bus, {signal: 0}))

        self.assertEqual(bus != 0 or not engages, self.safety.get_controls_allowed(), (name, bus))


class TestGmCameraEVSafety(TestGmCameraSafety, TestGmEVSafetyBase):
  pass


class TestGmCameraLongitudinalSafety(GmLongitudinalBase, TestGmCameraSafetyBase):
  TX_MSGS = [[0x180, 0], [0x315, 0], [0x2CB, 0], [0x370, 0],  # pt bus
             [0x184, 2]]  # camera bus
  FWD_BLACKLISTED_ADDRS = {2: [0x180, 0x2CB, 0x370, 0x315], 0: [0x184]}  # block LKAS, ACC messages and PSCMStatus
  RELAY_MALFUNCTION_ADDRS = {0: (0x180, 0x2CB, 0x370, 0x315), 2: (0x184,)}
  BUTTONS_BUS = 0  # rx only

  MAX_GAS = 1346
  MIN_GAS = -540  # maximum regen
  INACTIVE_GAS = -500

  @property
  def SAFETY_PARAM(self):
    return GMSafetyFlags.HW_CAM | GMSafetyFlags.HW_CAM_LONG | self.EXTRA_SAFETY_PARAM


class TestGmCameraLongitudinalEVSafety(TestGmCameraLongitudinalSafety, TestGmEVSafetyBase):
  pass


class TestGmIgnition(common.CanIgnitionSafetyTest):
  DBC = "gm_global_a_powertrain_generated"
  IGNITION_VALUES = range(4)
  IGNITION_ON_VALUES = {2, 3}  # SystemPowerMode 2=Run, 3=Crank Request

  def _ignition_msg(self, value, counter=None, bus=0):
    return self.packer.make_can_msg_safety("BCMGeneralPlatformStatus", bus, {"SystemPowerMode": value})


# OPGM variables
class GmInterceptorBase(common.CarSafetyTest):
  # A press is the average of the pedal's two sensors over 550, so with one sensor at 0 the other has to pass 1101
  GAS_PRESSED_THRESHOLD = 1101

  MAX_GAS_COMMAND: int
  MAX_GAS_COMMAND2: int

  MAX_PEDAL: float

  def _check_gas_command(self, regen=False):
    no_gas = (b"\x00\x00\x00\x00\x00\x00", b"\x00\x00\x00\x00\xff\xff")
    gas_bits = [(1 << bit).to_bytes(4, "little") + b"\x00\x00" for bit in range(32)]

    for brake, controls_allowed, gas in itertools.product((False, True), repeat=3):
      self._rx(self._user_brake_msg(brake))
      self._rx(self._user_gas_msg((self.GAS_PRESSED_THRESHOLD + 1) * gas))
      self.safety.set_controls_allowed(controls_allowed)

      for data in no_gas:
        self.assertTrue(self._tx(common.make_msg(0, 0x200, 6, data)), (brake, controls_allowed, gas, regen, data))

      allowed = not brake and controls_allowed and not gas and not regen
      for data in gas_bits:
        within_limits = int.from_bytes(data[:2]) <= self.MAX_GAS_COMMAND and int.from_bytes(data[2:4]) <= self.MAX_GAS_COMMAND2
        self.assertEqual(allowed and within_limits, self._tx(common.make_msg(0, 0x200, 6, data)), (brake, controls_allowed, gas, regen, data))

  def _gas_sensor_msg(self, gas, gas2):
    return self.packer.make_can_msg_safety("GAS_SENSOR", 0, {"INTERCEPTOR_GAS": gas, "INTERCEPTOR_GAS2": gas2})

  def _user_gas_msg(self, gas):
    return self._gas_sensor_msg(gas, 0)

  def test_gas_command(self):
    self._check_gas_command()

  def test_gas_command_limits(self):
    self.safety.set_controls_allowed(True)

    for pedal, allowed in ((self.MAX_PEDAL, True), (self.MAX_PEDAL + 0.02, False), (1., False)):
      _, data, _ = create_gas_interceptor_command(self.packer, pedal, 0)
      self.assertEqual(allowed, self._tx(common.make_msg(0, 0x200, 6, data)), pedal)

    for gas_command, gas_command2, allowed in ((self.MAX_GAS_COMMAND, self.MAX_GAS_COMMAND2, True), (self.MAX_GAS_COMMAND + 1, 0, False),
                                               (0, self.MAX_GAS_COMMAND2 + 1, False)):
      data = gas_command.to_bytes(2) + gas_command2.to_bytes(2) + b"\x00\x00"
      self.assertEqual(allowed, self._tx(common.make_msg(0, 0x200, 6, data)), (gas_command, gas_command2))

  def test_gas_pressed_second_sensor_bits(self):
    self._test_signal_bits(lambda gas: self._gas_sensor_msg(0, gas), self.safety.get_gas_pressed_prev, self.GAS_PRESSED_THRESHOLD)

  def test_gas_sensor_average(self):
    for gas, gas2, pressed in ((550, 550, False), (550, 551, False), (550, 552, True), (552, 550, True), (0xFFFF, 0xFFFF, True)):
      self._rx(self._gas_sensor_msg(gas, gas2))

      self.assertEqual(pressed, self.safety.get_gas_pressed_prev(), (gas, gas2))

  def test_gas_sensor_checks(self):
    # Stock's checksum and counter tests also pass with a message's checks switched off
    bad_checksum = self._user_gas_msg(0)
    bad_checksum[0].data[5] ^= 0xFF

    self.assertFalse(self._rx(bad_checksum))

    repeated = self._user_gas_msg(0)

    for _ in range(common.MAX_WRONG_COUNTERS + 1):
      valid = self._rx(repeated)

    self.assertFalse(valid)

  def test_gas_source(self):
    for pressed in (False, True):
      self._rx(self._user_gas_msg((self.GAS_PRESSED_THRESHOLD + 1) * pressed))

      for car_gas in range(2):
        self._rx(self.packer.make_can_msg_safety("AcceleratorPedal2", 0, {"AcceleratorPedal2": car_gas}))

        self.assertEqual(pressed, self.safety.get_gas_pressed_prev(), car_gas)


class GmInterceptorEVBase(GmInterceptorBase):
  def test_gas_command_regen(self):
    for regen in (True, False):
      self._rx(self._user_regen_msg(regen))

      self._check_gas_command(regen)


class TestGmCameraLongitudinalInterceptorSafety(GmInterceptorBase, TestGmCameraLongitudinalSafety):
  # 7% of the pedal in each command's own units
  MAX_GAS_COMMAND = 747
  MAX_GAS_COMMAND2 = 375

  TX_MSGS = [[0x180, 0], [0x315, 0], [0x2CB, 0], [0x370, 0], [0x200, 0],  # pt bus
             [0x184, 2]]  # camera bus

  MAX_PEDAL = STANDSTILL_PEDAL

  @property
  def SAFETY_PARAM(self):
    return GMSafetyFlags.GAS_INTERCEPTOR | super().SAFETY_PARAM


class TestGmCameraLongitudinalInterceptorEVSafety(GmInterceptorEVBase, TestGmCameraLongitudinalInterceptorSafety, TestGmEVSafetyBase):
  pass


class TestGmCameraLongitudinalInterceptorAscmSafety(TestGmCameraLongitudinalInterceptorEVSafety):
  DBC = "gm_global_a_powertrain_volt_generated"

  # The ASCM Volt's limits
  INACTIVE_GAS = -650
  MAX_GAS = 1018
  MIN_GAS = -650  # maximum regen

  # 7% of the pedal in each command's own units on the Volt's pedal
  MAX_GAS_COMMAND = 411
  MAX_GAS_COMMAND2 = 804

  @property
  def SAFETY_PARAM(self):
    return GMSafetyFlags.HW_ASCM_LONG | super().SAFETY_PARAM

  def _user_brake_msg(self, brake):
    return self.packer.make_can_msg_safety("EBCMBrakePedalPosition", 0, {"BrakePedalPosition": 8 * brake})

  def test_brake_source(self):
    for position, ecm_brake in itertools.product((0, 7, 8, 255), (False, True)):
      self._rx(self.packer.make_can_msg_safety("EBCMBrakePedalPosition", 0, {"BrakePedalPosition": position}))
      self._rx(self.packer.make_can_msg_safety("ECMEngineStatus", 0, {"BrakePressed": ecm_brake}))

      self.assertEqual(position >= 8, self.safety.get_brake_pressed_prev(), (position, ecm_brake))


class TestGmCameraNoAccSafety(TestGmCameraSafety):
  PCM_CRUISE = False

  BUTTONS_BUS = 0

  @property
  def SAFETY_PARAM(self):
    return GMSafetyFlags.NO_ACC | super().SAFETY_PARAM

  def _pcm_status_msg(self, enable):
    return self.packer.make_can_msg_safety("ECMEngineStatus", 0, {"CruiseActive": enable})

  def _user_brake_msg(self, brake):
    # The ECM reports the brake and cruise in one message, so this keeps cruise on for a test that has it or controls on
    cruise_on = self.safety.get_controls_allowed() or self.safety.get_cruise_engaged_prev()

    return self.packer.make_can_msg_safety("ECMEngineStatus", 0, {"BrakePressed": brake, "CruiseActive": cruise_on})

  def test_cruise_bits(self):
    for cruise, main_on in itertools.product(range(4), (False, True)):
      self._reset_safety_hooks()

      self._rx(self.packer.make_can_msg_safety("ECMEngineStatus", 0, {"CruiseActive": cruise, "CruiseMainOn": main_on}))

      self.assertEqual(cruise != 0, self.safety.get_controls_allowed(), (cruise, main_on))


class TestGmCameraNoAccEVSafety(TestGmCameraNoAccSafety, TestGmEVSafetyBase):
  pass


class TestGmCameraCcLongSafety(TestGmCameraNoAccSafety):
  @property
  def SAFETY_PARAM(self):
    return GMSafetyFlags.HW_CAM_LONG | super().SAFETY_PARAM

  def test_button_buses(self):
    for cruise_on, controls_allowed, gas_pressed in itertools.product((False, True), repeat=3):
      self._rx(self._pcm_status_msg(cruise_on))
      self.safety.set_controls_allowed(cruise_on)
      self._rx(self._user_gas_msg(gas_pressed))
      self.safety.set_controls_allowed(controls_allowed)

      for bus, button in itertools.product(range(3), range(8)):
        msg = self.packer.make_can_msg_safety("ASCMSteeringButton", bus, {"ACCButtons": button})

        speed_button = button in (Buttons.DECEL_SET, Buttons.RES_ACCEL) and controls_allowed and not gas_pressed
        allowed = bus == 0 and (button == Buttons.CANCEL or speed_button) and cruise_on
        self.assertEqual(allowed, self._tx(msg), (cruise_on, controls_allowed, gas_pressed, bus, button))


class TestGmCameraCcLongEVSafety(TestGmCameraCcLongSafety, TestGmEVSafetyBase):
  pass


class TestGmCameraNoAccInterceptorSafety(GmInterceptorEVBase, TestGmCameraSafetyBase, TestGmEVSafetyBase):
  # 66% of the pedal in each command's own units
  MAX_GAS_COMMAND = 1943
  MAX_GAS_COMMAND2 = 972

  FWD_BLACKLISTED_ADDRS = {0: [0x184], 2: [0x180]}  # block PSCMStatus and the LKAS message

  TX_MSGS = [[0x180, 0], [0x1E1, 0], [0x200, 0],  # pt bus
             [0x184, 2]]  # camera bus

  MAX_PEDAL = PEDAL_MAX

  SAFETY_PARAM = GMSafetyFlags.EV | GMSafetyFlags.GAS_INTERCEPTOR | GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACC

  def _check_cruise_state_ignored(self, controls_allowed):
    self.safety.set_controls_allowed(controls_allowed)

    for enable in (False, True, False):
      for msg in self._pcm_status_msgs(enable):
        self._rx(msg)

        self.assertEqual(controls_allowed, self.safety.get_controls_allowed(), enable)

  def _pcm_status_msg(self, enable):
    return self._pcm_status_msgs(enable)[1]

  def _pcm_status_msgs(self, enable):
    return (self.packer.make_can_msg_safety("AcceleratorPedal2", 0, {"CruiseState": enable}),
            self.packer.make_can_msg_safety("ECMEngineStatus", 0, {"CruiseActive": enable}))

  # openpilot is engaged with the buttons, as on a car with openpilot longitudinal
  test_cancel_button = GmLongitudinalBase.test_cancel_button
  test_set_resume_buttons = GmLongitudinalBase.test_set_resume_buttons

  def test_button_buses(self):
    for cruise_on, controls_allowed in itertools.product((False, True), repeat=2):
      self._rx(self._pcm_status_msg(cruise_on))
      self.safety.set_controls_allowed(controls_allowed)

      for bus, button in itertools.product(range(3), range(8)):
        msg = self.packer.make_can_msg_safety("ASCMSteeringButton", bus, {"ACCButtons": button})

        allowed = bus == 0 and button == Buttons.CANCEL and cruise_on
        self.assertEqual(allowed, self._tx(msg), (cruise_on, controls_allowed, bus, button))

  # openpilot doesn't use the car's own cruise with a pedal, so its state must neither engage nor disengage openpilot
  def test_disable_control_allowed_from_cruise(self):
    self._check_cruise_state_ignored(controls_allowed=True)

  def test_enable_control_allowed_from_cruise(self):
    self._check_cruise_state_ignored(controls_allowed=False)


class TestGmCameraNoAccPcmCruiseSafety(TestGmCameraSafety):
  BUTTONS_BUS = 0

  @property
  def SAFETY_PARAM(self):
    return GMSafetyFlags.NO_ACC | GMSafetyFlags.NO_ACC_PCM_CRUISE | super().SAFETY_PARAM


class TestGmCameraCcLongPcmCruiseSafety(TestGmCameraNoAccPcmCruiseSafety):
  @property
  def SAFETY_PARAM(self):
    return GMSafetyFlags.HW_CAM_LONG | super().SAFETY_PARAM

  test_button_buses = TestGmCameraCcLongSafety.test_button_buses


class TestGmSafetyParams(common.SafetyTestBase):
  SAFETY_MODEL = CarParams.SafetyModel.gm

  VOLT_ASCM_PARAM = GMSafetyFlags.EV | GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACCELERATOR_POS
  VOLT_PARAM = GMSafetyFlags.EV | GMSafetyFlags.GAS_INTERCEPTOR | GMSafetyFlags.HW_ASCM_LONG | GMSafetyFlags.HW_CAM | GMSafetyFlags.HW_CAM_LONG

  def _rx_messages(self, param):
    self.safety.set_safety_hooks(CarParams.SafetyModel.gm, param)

    config = self.safety.safety_a.setup.current_safety_config

    return {(config.rx_checks[i].msg[0].addr, config.rx_checks[i].msg[0].len) for i in range(config.rx_checks_len)}

  def _setup_state(self, param):
    self.safety.set_safety_hooks(CarParams.SafetyModel.gm, param)

    setup = libsafety_py.ffi.new("SafetySetup *", self.safety.safety_a.setup)
    setup.current_safety_param = 0

    return libsafety_py.ffi.buffer(setup)[:]

  def test_no_accelerator_pos_changes(self):
    # Besides the messages it waits for, the flag only changes where an electric car's brake is read, so the camera cars' tests cover the rest
    for param in (GMSafetyFlags.HW_CAM, GMSafetyFlags.EV | GMSafetyFlags.HW_CAM):
      setups = []
      for flag in (0, GMSafetyFlags.NO_ACCELERATOR_POS):
        self.safety.set_safety_hooks(CarParams.SafetyModel.gm, param | flag)
        setup = libsafety_py.ffi.new("SafetySetup *", self.safety.safety_a.setup)
        setup.current_safety_config.rx_checks = libsafety_py.ffi.NULL
        setup.current_safety_config.rx_checks_len = 0
        setup.current_safety_param = 0
        setup.gm_ebcm_brake = False
        setups.append(libsafety_py.ffi.buffer(setup)[:])

      self.assertEqual(*setups, param)

  def test_no_accelerator_pos_rx_checks(self):
    self.assertEqual(self._rx_messages(GMSafetyFlags.HW_CAM) - {(0xBE, 6)}, self._rx_messages(GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACCELERATOR_POS))

    volt_messages = self._rx_messages(CarInterface.get_non_essential_params(CAR.CHEVROLET_VOLT_ASCM).safetyConfigs[0].safetyParam)
    self.assertEqual(self._rx_messages(GMSafetyFlags.EV) - {(0xBE, 6)} | {(0xF1, 6)}, volt_messages)
    self.assertTrue(volt_messages <= VOLT_ASCM_MESSAGES.items())

  def test_other_modes(self):
    # The flags only change camera cars
    for param in (0, GMSafetyFlags.EV):
      for flags in (GMSafetyFlags.NO_ACC, GMSafetyFlags.NO_ACC_PCM_CRUISE, GMSafetyFlags.NO_ACC | GMSafetyFlags.NO_ACC_PCM_CRUISE):
        self.assertEqual(self._setup_state(param), self._setup_state(param | flags), (param, flags))

    camera_long = GMSafetyFlags.HW_CAM | GMSafetyFlags.HW_CAM_LONG

    for param in (GMSafetyFlags.HW_CAM, GMSafetyFlags.EV | GMSafetyFlags.HW_CAM, camera_long, camera_long | GMSafetyFlags.EV):
      self.assertEqual(self._setup_state(param), self._setup_state(param | GMSafetyFlags.NO_ACC_PCM_CRUISE), param)

    # The pedal's flag only changes electric cars without ACC, and cars with it whose ACC commands come from openpilot
    no_acc = GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACC

    for param in (0, GMSafetyFlags.EV, GMSafetyFlags.HW_CAM, GMSafetyFlags.EV | GMSafetyFlags.HW_CAM, no_acc, no_acc | GMSafetyFlags.HW_CAM_LONG):
      self.assertEqual(self._setup_state(param), self._setup_state(param | GMSafetyFlags.GAS_INTERCEPTOR), param)

    # The Volt's flag only changes electric cars with ACC whose ACC commands come from openpilot, with a pedal
    pedal = GMSafetyFlags.EV | GMSafetyFlags.GAS_INTERCEPTOR

    for param in (0, pedal, camera_long, camera_long | GMSafetyFlags.EV, camera_long | GMSafetyFlags.GAS_INTERCEPTOR, pedal | GMSafetyFlags.HW_CAM,
                  no_acc | pedal, no_acc | pedal | GMSafetyFlags.HW_CAM_LONG):
      self.assertEqual(self._setup_state(param), self._setup_state(param | GMSafetyFlags.HW_ASCM_LONG), param)

    # The flag for cars without 0xBE only changes camera cars with ACC and no pedal
    for param in (0, GMSafetyFlags.EV, no_acc, no_acc | GMSafetyFlags.EV, no_acc | pedal, camera_long | GMSafetyFlags.GAS_INTERCEPTOR, camera_long | pedal,
                  self.VOLT_PARAM):
      self.assertEqual(self._setup_state(param), self._setup_state(param | GMSafetyFlags.NO_ACCELERATOR_POS), param)

  def test_rx_checks(self):
    for candidate in sorted(CC_ONLY_CAR):
      param = CarInterface.get_non_essential_params(candidate).safetyConfigs[0].safetyParam

      messages = self._rx_messages(param)
      # Not every no-ACC car sends 0xBE
      stock_messages = self._rx_messages(param & ~(GMSafetyFlags.NO_ACC | GMSafetyFlags.NO_ACC_PCM_CRUISE))

      self.assertEqual(stock_messages - {(0xBE, 6)}, messages, candidate)

      for index, fingerprint in enumerate(FALLBACK_FINGERPRINTS[candidate]):
        self.assertTrue(messages <= fingerprint.items(), (candidate, index))

  def test_volt_brake(self):
    # Only the Volts with a pedal or the harness at the ASCM read the brake pedal's position
    for param in (self.VOLT_ASCM_PARAM, *(self.VOLT_ASCM_PARAM & ~flag for flag in self.VOLT_ASCM_PARAM),
                  self.VOLT_PARAM, self.VOLT_PARAM | GMSafetyFlags.NO_ACC, *(self.VOLT_PARAM & ~flag for flag in self.VOLT_PARAM)):
      self.safety.set_safety_hooks(CarParams.SafetyModel.gm, param)
      self.safety.safety_rx_hook(common.make_msg(0, 0xF1, 6, b"\x00\xff\x00\x00\x00\x00"))

      self.assertEqual(param in (self.VOLT_ASCM_PARAM, self.VOLT_PARAM), self.safety.get_brake_pressed_prev(), param)

  def test_volt_rx_checks(self):
    # The ASCM Volt's messages, the brake pedal's position, 6 bytes on every Volt, and the pedal's own
    self.assertEqual(self._rx_messages(GMSafetyFlags.EV) | {(0xF1, 6), (0x201, 6)}, self._rx_messages(self.VOLT_PARAM))

    for index, fingerprint in enumerate(FINGERPRINTS[CAR.CHEVROLET_VOLT]):
      self.assertEqual(6, fingerprint[0xF1], index)


if __name__ == "__main__":
  unittest.main()
