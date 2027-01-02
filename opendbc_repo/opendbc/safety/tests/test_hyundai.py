#!/usr/bin/env python3
import random
import unittest

from opendbc.car.hyundai.values import HyundaiSafetyFlags
from opendbc.car.structs import CarParams
import opendbc.safety.tests.common as common
import opendbc.safety.tests.hyundai_common as hyundai_common
from opendbc.safety.tests.libsafety import libsafety_py


class TestHyundaiSafety(hyundai_common.HyundaiButtonBase, common.CarSafetyTest, common.DriverTorqueSteeringSafetyTest, common.SteerRequestCutSafetyTest):
  DBC = "hyundai_can_generated"
  SAFETY_MODEL = CarParams.SafetyModel.hyundai

  TX_MSGS = [[0x340, 0], [0x4F1, 0], [0x485, 0]]
  STANDSTILL_THRESHOLD = 12  # 0.375 kph
  RELAY_MALFUNCTION_ADDRS = {0: (0x340, 0x485)}  # LKAS11
  FWD_BLACKLISTED_ADDRS = {2: [0x340, 0x485]}

  MAX_RATE_UP = 3
  MAX_RATE_DOWN = 7
  MAX_TORQUE_LOOKUP = [0], [384]
  MAX_RT_DELTA = 112
  DRIVER_TORQUE_ALLOWANCE = 50
  DRIVER_TORQUE_FACTOR = 2

  # Safety around steering req bit
  MIN_VALID_STEERING_FRAMES = 89
  MAX_INVALID_STEERING_FRAMES = 2

  LFAHDA_MFC_LEN = 4

  PT_BUS = 0

  def _button_msg(self, buttons, main_button=0, bus=None):
    if bus is None:
      bus = self.PT_BUS
    values = {"CF_Clu_CruiseSwState": buttons, "CF_Clu_CruiseSwMain": main_button}
    return self.packer.make_can_msg_safety("CLU11", bus, values)

  def _user_gas_msg(self, gas):
    values = {"CF_Ems_AclAct": gas}
    return self.packer.make_can_msg_safety("EMS16", self.PT_BUS, values)

  def _user_brake_msg(self, brake):
    values = {"DriverOverride": 2 if brake else random.choice((0, 1, 3))}
    return self.packer.make_can_msg_safety("TCS13", self.PT_BUS, values)

  def _speed_msg(self, speed):
    # safety doesn't scale, so undo the scaling. It only reads two wheels
    values = {"WHL_SPD_%s" % s: speed * 0.03125 for s in ("FL", "RR")}
    return self.packer.make_can_msg_safety("WHL_SPD11", self.PT_BUS, values)

  def _pcm_status_msg(self, enable):
    values = {"ACCMode": enable}
    return self.packer.make_can_msg_safety("SCC12", self.SCC_BUS, values)

  def _torque_driver_msg(self, torque):
    values = {"CR_Mdps_StrColTq": torque}
    return self.packer.make_can_msg_safety("MDPS12", self.PT_BUS, values)

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"CR_Lkas_StrToqReq": torque, "CF_Lkas_ActToi": steer_req}
    return self.packer.make_can_msg_safety("LKAS11", 0, values)

  def test_lfahda_mfc_tx_length(self):
    for length in (4, 8):
      self.assertEqual(length == self.LFAHDA_MFC_LEN, self._tx(common.make_msg(0, 0x485, length)))

  def test_other_gas_msgs_ignored(self):
    # E_EMS11 shares the gas RX slot, but is only parsed with the EV or hybrid gas flags
    if not (self.SAFETY_PARAM & (HyundaiSafetyFlags.EV_GAS | HyundaiSafetyFlags.HYBRID_GAS)):
      self.assertTrue(self._rx(self.packer.make_can_msg_safety("E_EMS11", self.PT_BUS, {"Accel_Pedal_Pos": 1, "CR_Vcu_AccPedDep_Pos": 1})))
      self.assertFalse(self.safety.get_gas_pressed_prev())
    if self.SAFETY_PARAM & (HyundaiSafetyFlags.EV_GAS | HyundaiSafetyFlags.HYBRID_GAS | HyundaiSafetyFlags.FCEV_GAS):
      self.assertTrue(self._rx(self.packer.make_can_msg_safety("EMS16", 0, {"CF_Ems_AclAct": 1})))
      self.assertFalse(self.safety.get_gas_pressed_prev())


class TestHyundaiSafetyAltLimits(TestHyundaiSafety):
  SAFETY_PARAM = HyundaiSafetyFlags.ALT_LIMITS

  MAX_RATE_UP = 2
  MAX_RATE_DOWN = 3
  MAX_TORQUE_LOOKUP = [0], [270]

class TestHyundaiSafetyAltLimits2(TestHyundaiSafety):
  SAFETY_PARAM = HyundaiSafetyFlags.ALT_LIMITS_2

  MAX_RATE_UP = 2
  MAX_RATE_DOWN = 3
  MAX_TORQUE_LOOKUP = [0], [170]

class TestHyundaiSafetyCameraSCC(TestHyundaiSafety):
  SAFETY_PARAM = HyundaiSafetyFlags.CAMERA_SCC

  BUTTONS_TX_BUS = 2  # tx on 2, rx on 0
  SCC_BUS = 2  # rx on 2

class TestHyundaiSafetyCameraSCCRefresh(TestHyundaiSafetyCameraSCC):
  SAFETY_PARAM = HyundaiSafetyFlags.CAMERA_SCC | HyundaiSafetyFlags.CAN_REFRESH_MSGS

  LFAHDA_MFC_LEN = 8

class TestHyundaiSafetyCanCanfdBlended(TestHyundaiSafetyAltLimits):
  DBC = "hyundai_palisade_2023_generated"
  SAFETY_PARAM = HyundaiSafetyFlags.CAN_CANFD_BLENDED | HyundaiSafetyFlags.ALT_LIMITS

  LFAHDA_MFC_LEN = 8

  def test_other_gas_msgs_ignored(self):
    self.packer = common.CANPackerSafety("hyundai_can_generated")  # E_EMS11 isn't in these cars' DBC
    super().test_other_gas_msgs_ignored()

  def test_scc12_captured_frames(self):
    # frames of a Telluride's radar with cruise off, on, and engaged
    for dat, engaged in (("90e0fe070000f81f", False), ("7d30fe4f0082f81f", False), ("bf70ee1980824807", True)):
      self._reset_safety_hooks()
      self._rx(self._button_msg(hyundai_common.Buttons.SET))
      self.assertTrue(self._rx(libsafety_py.make_CANPacket(0x421, self.SCC_BUS, bytes.fromhex(dat))))
      self.assertEqual(engaged, self.safety.get_controls_allowed())

  def test_scc12_bad_frames(self):
    self.assertFalse(self._rx(libsafety_py.make_CANPacket(0x421, self.SCC_BUS, bytes.fromhex("bf70ee1980824806"))))

    # a counter that stands still
    for _ in range(common.MAX_WRONG_COUNTERS):
      valid = self._rx(libsafety_py.make_CANPacket(0x421, self.SCC_BUS, bytes.fromhex("bf70ee1980824807")))
    self.assertFalse(valid)

  def test_no_longitudinal(self):
    self.safety.set_safety_hooks(self.SAFETY_MODEL, self.SAFETY_PARAM | HyundaiSafetyFlags.LONG)
    self.safety.init_tests()
    self.test_button_sends()

    self.safety.set_controls_allowed(True)
    for addr in (0x389, 0x420, 0x421, 0x50A):
      self.assertFalse(self._tx(common.make_msg(self.SCC_BUS, addr)))

class TestHyundaiSafetyCanCanfdBlendedLKASteering(TestHyundaiSafetyCanCanfdBlended):
  SAFETY_PARAM = HyundaiSafetyFlags.CAN_CANFD_BLENDED | HyundaiSafetyFlags.ALT_LIMITS | HyundaiSafetyFlags.CANFD_LKA_STEER_MSG

  TX_MSGS = [[0x50, 0], [0x2A4, 0], [0x4F1, 1]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x50, 0x2A4)}  # LKAS, CAM_0x2A4
  FWD_BLACKLISTED_ADDRS = {2: [0x50, 0x2A4]}

  LFAHDA_MFC_LEN = None  # not sent

  PT_BUS = 1
  SCC_BUS = 1
  BUTTONS_TX_BUS = 1

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"StrTqReqVal": torque, "ActToiSta": steer_req}
    return self.packer.make_can_msg_safety("LKAS", 0, values)

  def test_only_on_blended_cars(self):
    # the other Hyundai CAN cars keep their steering message, its limits, and their buses with this flag
    self.packer = common.CANPackerSafety("hyundai_can_generated")
    for safety_model, safety_param in ((CarParams.SafetyModel.hyundai, HyundaiSafetyFlags.CANFD_LKA_STEER_MSG),
                                       (CarParams.SafetyModel.hyundaiLegacy, self.SAFETY_PARAM)):
      self.safety.set_safety_hooks(safety_model, safety_param)
      self.safety.init_tests()
      self._rx(self.packer.make_can_msg_safety("CLU11", 0, {"CF_Clu_CruiseSwState": hyundai_common.Buttons.SET}))
      self.assertTrue(self._rx(self.packer.make_can_msg_safety("SCC12", 0, {"ACCMode": 1})))
      self.assertTrue(self.safety.get_controls_allowed())

      for torque in (0, 100):
        self.assertEqual(torque == 0, self._tx(self.packer.make_can_msg_safety("LKAS11", 0, {"CR_Lkas_StrToqReq": torque, "CF_Lkas_ActToi": 1})))
      self.assertFalse(self._tx(common.make_msg(0, 0x50, 16)))

  def test_tx_buses_and_lengths(self):
    self.safety.set_controls_allowed(True)
    for bus in range(3):
      self.assertEqual(bus == 0, self._tx(self.packer.make_can_msg_safety("LKAS", bus, {"StrTqReqVal": 0})))
      self.assertEqual(bus == 1, self._tx(self.packer.make_can_msg_safety("CLU11", bus, {"CF_Clu_CruiseSwState": hyundai_common.Buttons.RESUME})))
      for length in (8, 24):
        self.assertEqual((bus, length) == (0, 24), self._tx(common.make_msg(bus, 0x2A4, length)))

class TestHyundaiSafetyFCEV(TestHyundaiSafety):
  SAFETY_PARAM = HyundaiSafetyFlags.FCEV_GAS

  def _user_gas_msg(self, gas):
    values = {"ACCELERATOR_PEDAL": gas}
    return self.packer.make_can_msg_safety("FCEV_ACCELERATOR", 0, values)


class TestHyundaiSafetySendMDPS12(TestHyundaiSafety):
  SAFETY_PARAM = HyundaiSafetyFlags.SEND_MDPS12

  TX_MSGS = [[0x340, 0], [0x4F1, 0], [0x485, 0], [0x251, 2]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x340, 0x485), 2: (0x251,)}  # LKAS11, LFAHDA_MFC, MDPS12
  FWD_BLACKLISTED_ADDRS = {2: [0x340, 0x485], 0: [0x251]}

  def test_mdps12_allowed(self):
    self.assertTrue(self._tx(self.packer.make_can_msg_safety("MDPS12", 2, {})))


class TestHyundaiLegacySafety(TestHyundaiSafety):
  SAFETY_MODEL = CarParams.SafetyModel.hyundaiLegacy

class TestHyundaiLegacySafetyEV(TestHyundaiSafety):
  SAFETY_MODEL = CarParams.SafetyModel.hyundaiLegacy
  SAFETY_PARAM = HyundaiSafetyFlags.EV_GAS

  def _user_gas_msg(self, gas):
    values = {"Accel_Pedal_Pos": gas}
    return self.packer.make_can_msg_safety("E_EMS11", 0, values)


class TestHyundaiLegacySafetyHEV(TestHyundaiSafety):
  SAFETY_MODEL = CarParams.SafetyModel.hyundaiLegacy
  SAFETY_PARAM = HyundaiSafetyFlags.HYBRID_GAS

  def _user_gas_msg(self, gas):
    values = {"CR_Vcu_AccPedDep_Pos": gas}
    return self.packer.make_can_msg_safety("E_EMS11", 0, values)


class TestHyundaiLongitudinalSafety(hyundai_common.HyundaiLongitudinalBase, TestHyundaiSafety):
  SAFETY_PARAM = HyundaiSafetyFlags.LONG

  TX_MSGS = [[0x340, 0], [0x4F1, 0], [0x485, 0], [0x420, 0], [0x421, 0], [0x50A, 0], [0x389, 0], [0x4A2, 0], [0x38D, 0], [0x483, 0], [0x7D0, 0]]

  FWD_BLACKLISTED_ADDRS = {2: [0x340, 0x485, 0x421, 0x420, 0x50A, 0x389]}

  RELAY_MALFUNCTION_ADDRS = {0: (0x340, 0x485, 0x421, 0x420, 0x50A, 0x389)}  # LKAS11, LFAHDA_MFC, SCC12, SCC11, SCC13, SCC14

  DISABLED_ECU_UDS_MSG = (0x7D0, 0)

  def test_button_sends(self):
    # buttons aren't restricted with openpilot longitudinal
    for btn in range(8):
      self.assertTrue(self._tx(self._button_msg(btn)))

  def _accel_msg(self, accel, aeb_req=False, aeb_decel=0, aeb_stop_req=False, accel_value=None):
    values = {
      "aReqRaw": accel,
      "aReqValue": accel if accel_value is None else accel_value,
      "AEB_CmdAct": int(aeb_req),
      "AEB_StopReq": int(aeb_stop_req),
      "CR_VSM_DecCmd": aeb_decel,
    }
    return self.packer.make_can_msg_safety("SCC12", self.SCC_BUS, values)

  def _fca11_msg(self, idx=0, vsm_aeb_req=False, fca_aeb_req=False, aeb_decel=0):
    values = {
      "CR_FCA_Alive": idx % 0xF,
      "FCA_Status": 2,
      "CR_VSM_DecCmd": aeb_decel,
      "CF_VSM_DecCmdAct": int(vsm_aeb_req),
      "FCA_CmdAct": int(fca_aeb_req),
    }
    return self.packer.make_can_msg_safety("FCA11", 0, values)

  def test_no_aeb_fca11(self):
    self.assertTrue(self._tx(self._fca11_msg()))
    self.assertFalse(self._tx(self._fca11_msg(vsm_aeb_req=True)))
    self.assertFalse(self._tx(self._fca11_msg(fca_aeb_req=True)))
    self.assertFalse(self._tx(self._fca11_msg(aeb_decel=1.0)))

  def test_no_aeb_scc12(self):
    self.assertTrue(self._tx(self._accel_msg(0)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_req=True)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_decel=1.0)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_stop_req=True)))

  def test_accel_signals_checked_independently(self):
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._accel_msg(0, accel_value=0)))
    self.assertFalse(self._tx(self._accel_msg(0, accel_value=5.0)))
    self.assertFalse(self._tx(self._accel_msg(5.0, accel_value=0)))


class TestHyundaiLongitudinalSafetyCameraSCC(hyundai_common.HyundaiLongitudinalBase, TestHyundaiSafety):
  SAFETY_PARAM = HyundaiSafetyFlags.LONG | HyundaiSafetyFlags.CAMERA_SCC

  TX_MSGS = [[0x340, 0], [0x4F1, 2], [0x485, 0], [0x420, 0], [0x421, 0], [0x50A, 0], [0x389, 0], [0x4A2, 0]]

  FWD_BLACKLISTED_ADDRS = {2: [0x340, 0x485, 0x420, 0x421, 0x50A, 0x389]}
  RELAY_MALFUNCTION_ADDRS = {0: (0x340, 0x485, 0x421, 0x420, 0x50A, 0x389)}  # LKAS11, LFAHDA_MFC, SCC12, SCC11, SCC13, SCC14

  def _accel_msg(self, accel, aeb_req=False, aeb_decel=0, aeb_stop_req=False, accel_value=None):
    values = {
      "aReqRaw": accel,
      "aReqValue": accel if accel_value is None else accel_value,
      "AEB_CmdAct": int(aeb_req),
      "AEB_StopReq": int(aeb_stop_req),
      "CR_VSM_DecCmd": aeb_decel,
    }
    return self.packer.make_can_msg_safety("SCC12", self.SCC_BUS, values)

  def test_no_aeb_scc12(self):
    self.assertTrue(self._tx(self._accel_msg(0)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_req=True)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_decel=1.0)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_stop_req=True)))

  def test_accel_signals_checked_independently(self):
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._accel_msg(0, accel_value=0)))
    self.assertFalse(self._tx(self._accel_msg(0, accel_value=5.0)))
    self.assertFalse(self._tx(self._accel_msg(5.0, accel_value=0)))

  def test_tester_present_allowed(self):
    pass


class TestHyundaiSafetyFCEVLong(TestHyundaiLongitudinalSafety, TestHyundaiSafetyFCEV):
  SAFETY_PARAM = HyundaiSafetyFlags.FCEV_GAS | HyundaiSafetyFlags.LONG


if __name__ == "__main__":
  unittest.main()
