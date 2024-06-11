#!/usr/bin/env python3
import random
import unittest
from panda import Panda
from panda.tests.libpanda import libpanda_py
import panda.tests.safety.common as common
from panda.tests.safety.common import CANPackerPanda
from panda.tests.safety.hyundai_common import Buttons, HyundaiButtonBase, HyundaiLongitudinalBase


# 4 bit checkusm used in some hyundai messages
# lives outside the can packer because we never send this msg
def checksum(msg):
  addr, t, dat, bus = msg

  chksum = 0
  if addr == 0x386:
    for i, b in enumerate(dat):
      for j in range(8):
        # exclude checksum and counter bits
        if (i != 1 or j < 6) and (i != 3 or j < 6) and (i != 5 or j < 6) and (i != 7 or j < 6):
          bit = (b >> j) & 1
        else:
          bit = 0
        chksum += bit
    chksum = (chksum ^ 9) & 0xF
    ret = bytearray(dat)
    ret[5] |= (chksum & 0x3) << 6
    ret[7] |= (chksum & 0xc) << 4
  else:
    for i, b in enumerate(dat):
      if addr in [0x260, 0x421] and i == 7:
        b &= 0x0F if addr == 0x421 else 0xF0
      elif addr == 0x394 and i == 6:
        b &= 0xF0
      elif addr == 0x394 and i == 7:
        continue
      chksum += sum(divmod(b, 16))
    chksum = (16 - chksum) % 16
    ret = bytearray(dat)
    ret[6 if addr == 0x394 else 7] |= chksum << (4 if addr == 0x421 else 0)

  return addr, t, ret, bus


class TestHyundaiSafety(HyundaiButtonBase, common.PandaCarSafetyTest, common.DriverTorqueSteeringSafetyTest, common.SteerRequestCutSafetyTest):
  TX_MSGS = [[0x340, 0], [0x4F1, 0], [0x485, 0]]
  STANDSTILL_THRESHOLD = 12  # 0.375 kph
  RELAY_MALFUNCTION_ADDRS = {0: (0x340,)}  # LKAS11
  FWD_BLACKLISTED_ADDRS = {2: [0x340, 0x485]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  MAX_RATE_UP = 3
  MAX_RATE_DOWN = 7
  MAX_TORQUE = 384
  MAX_RT_DELTA = 112
  RT_INTERVAL = 250000
  DRIVER_TORQUE_ALLOWANCE = 50
  DRIVER_TORQUE_FACTOR = 2

  # Safety around steering req bit
  MIN_VALID_STEERING_FRAMES = 89
  MAX_INVALID_STEERING_FRAMES = 2
  MIN_VALID_STEERING_RT_INTERVAL = 810000  # a ~10% buffer, can send steer up to 110Hz

  LFAHDA_MFC_LEN = 4

  PT_BUS = 0

  cnt_gas = 0
  cnt_speed = 0
  cnt_brake = 0
  cnt_cruise = 0
  cnt_button = 0

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, 0)
    self.safety.init_tests()

  def _button_msg(self, buttons, main_button=0, bus=None):
    if bus is None:
      bus = self.PT_BUS
    values = {"CF_Clu_CruiseSwState": buttons, "CF_Clu_CruiseSwMain": main_button, "CF_Clu_AliveCnt1": self.cnt_button}
    self.__class__.cnt_button += 1
    return self.packer.make_can_msg_panda("CLU11", bus, values)

  def _user_gas_msg(self, gas):
    values = {"CF_Ems_AclAct": gas, "AliveCounter": self.cnt_gas % 4}
    self.__class__.cnt_gas += 1
    return self.packer.make_can_msg_panda("EMS16", self.PT_BUS, values, fix_checksum=checksum)

  def _user_brake_msg(self, brake):
    values = {"DriverOverride": 2 if brake else random.choice((0, 1, 3)),
              "AliveCounterTCS": self.cnt_brake % 8}
    self.__class__.cnt_brake += 1
    return self.packer.make_can_msg_panda("TCS13", self.PT_BUS, values, fix_checksum=checksum)

  def _speed_msg(self, speed):
    # panda safety doesn't scale, so undo the scaling
    values = {"WHL_SPD_%s" % s: speed * 0.03125 for s in ["FL", "FR", "RL", "RR"]}
    values["WHL_SPD_AliveCounter_LSB"] = (self.cnt_speed % 16) & 0x3
    values["WHL_SPD_AliveCounter_MSB"] = (self.cnt_speed % 16) >> 2
    self.__class__.cnt_speed += 1
    return self.packer.make_can_msg_panda("WHL_SPD11", self.PT_BUS, values, fix_checksum=checksum)

  def _pcm_status_msg(self, enable):
    values = {"ACCMode": enable, "CR_VSM_Alive": self.cnt_cruise % 16}
    self.__class__.cnt_cruise += 1
    return self.packer.make_can_msg_panda("SCC12", self.SCC_BUS, values, fix_checksum=checksum)

  def _torque_driver_msg(self, torque):
    values = {"CR_Mdps_StrColTq": torque}
    return self.packer.make_can_msg_panda("MDPS12", self.PT_BUS, values)

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"CR_Lkas_StrToqReq": torque, "CF_Lkas_ActToi": steer_req}
    return self.packer.make_can_msg_panda("LKAS11", 0, values)

  def _required_msgs(self):
    return [self._button_msg(0), self._pcm_status_msg(False), self._speed_msg(0), self._torque_driver_msg(0), self._user_brake_msg(False),
            self._user_gas_msg(0)]

  def test_lfahda_mfc_tx_length(self):
    for length in (4, 8):
      self.assertEqual(length == self.LFAHDA_MFC_LEN, self._tx(common.make_msg(0, 0x485, length)))

  def test_required_messages(self):
    self._check_required_msgs(self._required_msgs())


class TestHyundaiSafetyAltLimits(TestHyundaiSafety):
  MAX_RATE_UP = 2
  MAX_RATE_DOWN = 3
  MAX_TORQUE = 270

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_ALT_LIMITS)
    self.safety.init_tests()


class TestHyundaiSafetyCameraSCC(TestHyundaiSafety):
  BUTTONS_TX_BUS = 2  # tx on 2, rx on 0
  SCC_BUS = 2  # rx on 2

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_CAMERA_SCC)
    self.safety.init_tests()


class TestHyundaiSafetyCameraSCCRefresh(TestHyundaiSafetyCameraSCC):
  RELAY_MALFUNCTION_ADDRS = {0: (0x340, 0x485)}  # LKAS11, LFAHDA_MFC

  LFAHDA_MFC_LEN = 8

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_CAMERA_SCC | Panda.FLAG_HYUNDAI_CAN_REFRESH_MSGS)
    self.safety.init_tests()


class TestHyundaiSafetyCanCanfdBlended(TestHyundaiSafetyAltLimits):
  RELAY_MALFUNCTION_ADDRS = {0: (0x340, 0x485)}  # LKAS11, LFAHDA_MFC

  LFAHDA_MFC_LEN = 8

  SAFETY_PARAM = Panda.FLAG_HYUNDAI_CAN_CANFD_BLENDED | Panda.FLAG_HYUNDAI_ALT_LIMITS

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_palisade_2023_generated")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, self.SAFETY_PARAM)
    self.safety.init_tests()

  def _pcm_status_msg(self, enable):
    values = {"ACCMode": enable, "CR_VSM_Alive": self.cnt_cruise % 15}
    self.__class__.cnt_cruise += 1
    return self.packer.make_can_msg_panda("SCC12", self.SCC_BUS, values)

  def test_scc12_captured_frames(self):
    # frames of a Telluride's radar with cruise off, on, and engaged
    for dat, engaged in (("90e0fe070000f81f", False), ("7d30fe4f0082f81f", False), ("bf70ee1980824807", True)):
      self._reset_safety_hooks()
      self._rx(self._button_msg(Buttons.SET))
      self.assertTrue(self._rx(libpanda_py.make_CANPacket(0x421, self.SCC_BUS, bytes.fromhex(dat))))
      self.assertEqual(engaged, self.safety.get_controls_allowed())

  def test_scc12_bad_frames(self):
    self.assertFalse(self._rx(libpanda_py.make_CANPacket(0x421, self.SCC_BUS, bytes.fromhex("bf70ee1980824806"))))

    # a counter that stands still
    for _ in range(common.MAX_WRONG_COUNTERS):
      valid = self._rx(libpanda_py.make_CANPacket(0x421, self.SCC_BUS, bytes.fromhex("bf70ee1980824807")))
    self.assertFalse(valid)

  def test_no_longitudinal(self):
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, self.SAFETY_PARAM | Panda.FLAG_HYUNDAI_LONG)
    self.safety.init_tests()
    self.test_button_sends()

    self.safety.set_controls_allowed(True)
    for addr in (0x389, 0x420, 0x421, 0x50A):
      self.assertFalse(self._tx(common.make_msg(self.SCC_BUS, addr)))


class TestHyundaiSafetyCanCanfdBlendedHDA2(TestHyundaiSafetyCanCanfdBlended):
  TX_MSGS = [[0x50, 0], [0x2A4, 0], [0x4F1, 1]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x50, 0x2A4)}  # LKAS, CAM_0x2A4
  FWD_BLACKLISTED_ADDRS = {2: [0x50, 0x2A4]}

  LFAHDA_MFC_LEN = None  # not sent

  PT_BUS = 1
  SCC_BUS = 1
  BUTTONS_TX_BUS = 1

  SAFETY_PARAM = Panda.FLAG_HYUNDAI_CAN_CANFD_BLENDED | Panda.FLAG_HYUNDAI_ALT_LIMITS | Panda.FLAG_HYUNDAI_CANFD_HDA2

  def _torque_cmd_msg(self, torque, steer_req=1):
    values = {"TORQUE_REQUEST": torque, "STEER_REQ": steer_req}
    return self.packer.make_can_msg_panda("LKAS", 0, values)

  def test_only_on_blended_cars(self):
    # the other Hyundai CAN cars keep their steering message, its limits, and their buses with this flag
    self.packer = CANPackerPanda("hyundai_kia_generic")
    for safety_mode, safety_param in ((Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_CANFD_HDA2), (Panda.SAFETY_HYUNDAI_LEGACY, self.SAFETY_PARAM)):
      self.safety.set_safety_hooks(safety_mode, safety_param)
      self.safety.init_tests()
      self._rx(self.packer.make_can_msg_panda("CLU11", 0, {"CF_Clu_CruiseSwState": Buttons.SET}))
      self.assertTrue(self._rx(self.packer.make_can_msg_panda("SCC12", 0, {"ACCMode": 1}, fix_checksum=checksum)))
      self.assertTrue(self.safety.get_controls_allowed())

      for torque in (0, 100):
        self.assertEqual(torque == 0, self._tx(self.packer.make_can_msg_panda("LKAS11", 0, {"CR_Lkas_StrToqReq": torque, "CF_Lkas_ActToi": 1})))
      self.assertFalse(self._tx(common.make_msg(0, 0x50, 16)))

  def test_tx_buses_and_lengths(self):
    self.safety.set_controls_allowed(True)
    for bus in range(3):
      self.assertEqual(bus == 0, self._tx(self.packer.make_can_msg_panda("LKAS", bus, {"TORQUE_REQUEST": 0})))
      self.assertEqual(bus == 1, self._tx(self._button_msg(Buttons.RESUME, bus=bus)))
      for length in (8, 24):
        self.assertEqual((bus, length) == (0, 24), self._tx(common.make_msg(bus, 0x2A4, length)))


class TestHyundaiSafetyFCEV(TestHyundaiSafety):
  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_FCEV_GAS)
    self.safety.init_tests()

  def _engine_gas_msg(self, gas):
    return super()._user_gas_msg(gas)

  def _user_gas_msg(self, gas):
    values = {"ACCELERATOR_PEDAL": gas}
    return self.packer.make_can_msg_panda("FCEV_ACCELERATOR", 0, values)

  def _required_msgs(self):
    return [*super()._required_msgs(), self._engine_gas_msg(0)]

  def test_engine_gas_ignored(self):
    for gas in (1, 0):
      self.assertTrue(self._rx(self._user_gas_msg(gas)))
      self.assertTrue(self._rx(self._engine_gas_msg(1 - gas)))
      self.assertEqual(bool(gas), self.safety.get_gas_pressed_prev())

  def test_longitudinal(self):
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_FCEV_GAS | Panda.FLAG_HYUNDAI_LONG)
    self.safety.init_tests()

    self._check_required_msgs([self._button_msg(0), self._speed_msg(0), self._torque_driver_msg(0), self._user_brake_msg(False), self._user_gas_msg(0),
                               self._engine_gas_msg(0)])

    accel_msg = self.packer.make_can_msg_panda("SCC12", 0, {"aReqRaw": 1, "aReqValue": 1})
    for gas in (0, 1):
      self.assertTrue(self._rx(self._user_gas_msg(gas)))
      self.safety.set_controls_allowed(True)
      self.assertEqual(not gas, self._tx(accel_msg))

  def test_pedal_ignored_on_other_cars(self):
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, 0)

    self.assertTrue(self._rx(self._user_gas_msg(1)))
    self.assertFalse(self.safety.get_gas_pressed_prev())


class TestHyundaiSafetySendMDPS12(TestHyundaiSafety):
  TX_MSGS = [[0x340, 0], [0x4F1, 0], [0x485, 0], [0x251, 2]]
  RELAY_MALFUNCTION_ADDRS = {0: (0x340,), 2: (0x251,)}  # LKAS11, MDPS12
  FWD_BLACKLISTED_ADDRS = {2: [0x340, 0x485], 0: [0x251]}

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_SEND_MDPS12)
    self.safety.init_tests()

  def test_mdps12_allowed(self):
    self.assertTrue(self._tx(self.packer.make_can_msg_panda("MDPS12", 2, {})))

  def test_only_on_radar_scc_cars(self):
    # the flag does nothing with a camera SCC, CAN FD messages, openpilot longitudinal, or the legacy mode
    for safety_mode, safety_param in ((Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_CAMERA_SCC), (Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_CAN_CANFD_BLENDED),
                                      (Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_LONG), (Panda.SAFETY_HYUNDAI_LEGACY, 0)):
      self.setUp()
      self.safety.set_safety_hooks(safety_mode, Panda.FLAG_HYUNDAI_SEND_MDPS12 | safety_param)
      self.assertEqual(2, self.safety.safety_fwd_hook(0, 0x251))
      self.assertFalse(self._tx(self.packer.make_can_msg_panda("MDPS12", 2, {})))


class TestHyundaiLegacySafety(TestHyundaiSafety):
  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_LEGACY, 0)
    self.safety.init_tests()


class TestHyundaiLegacySafetyEV(TestHyundaiSafety):
  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_LEGACY, 1)
    self.safety.init_tests()

  def _user_gas_msg(self, gas):
    values = {"Accel_Pedal_Pos": gas}
    return self.packer.make_can_msg_panda("E_EMS11", 0, values, fix_checksum=checksum)


class TestHyundaiLegacySafetyHEV(TestHyundaiSafety):
  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI_LEGACY, 2)
    self.safety.init_tests()

  def _user_gas_msg(self, gas):
    values = {"CR_Vcu_AccPedDep_Pos": gas}
    return self.packer.make_can_msg_panda("E_EMS11", 0, values, fix_checksum=checksum)

class TestHyundaiLongitudinalSafety(HyundaiLongitudinalBase, TestHyundaiSafety):
  TX_MSGS = [[0x340, 0], [0x4F1, 0], [0x485, 0], [0x420, 0], [0x421, 0], [0x50A, 0], [0x389, 0], [0x4A2, 0], [0x38D, 0], [0x483, 0], [0x7D0, 0]]

  RELAY_MALFUNCTION_ADDRS = {0: (0x340, 0x421)}  # LKAS11, SCC12

  DISABLED_ECU_UDS_MSG = (0x7D0, 0)
  DISABLED_ECU_ACTUATION_MSG = (0x421, 0)

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_LONG)
    self.safety.init_tests()

  def _accel_msg(self, accel, aeb_req=False, aeb_decel=0, aeb_stop_req=False):
    values = {
      "aReqRaw": accel,
      "aReqValue": accel,
      "AEB_CmdAct": int(aeb_req),
      "AEB_StopReq": int(aeb_stop_req),
      "CR_VSM_DecCmd": aeb_decel,
    }
    return self.packer.make_can_msg_panda("SCC12", self.SCC_BUS, values)

  def _fca11_msg(self, idx=0, vsm_aeb_req=False, fca_aeb_req=False, aeb_decel=0):
    values = {
      "CR_FCA_Alive": idx % 0xF,
      "FCA_Status": 2,
      "CR_VSM_DecCmd": aeb_decel,
      "CF_VSM_DecCmdAct": int(vsm_aeb_req),
      "FCA_CmdAct": int(fca_aeb_req),
    }
    return self.packer.make_can_msg_panda("FCA11", 0, values)

  def _required_msgs(self):
    return [self._button_msg(0), self._speed_msg(0), self._torque_driver_msg(0), self._user_brake_msg(False), self._user_gas_msg(0)]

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


class TestHyundaiLongitudinalSafetyCameraSCC(HyundaiLongitudinalBase, TestHyundaiSafety):
  TX_MSGS = [[0x340, 0], [0x4F1, 2], [0x485, 0], [0x420, 0], [0x421, 0], [0x50A, 0], [0x389, 0], [0x4A2, 0]]

  FWD_BLACKLISTED_ADDRS = {2: [0x340, 0x485, 0x420, 0x421, 0x50A, 0x389]}
  RELAY_MALFUNCTION_ADDRS = {0: (0x340, 0x485, 0x421, 0x420, 0x50A, 0x389)}  # LKAS11, LFAHDA_MFC, SCC12, SCC11, SCC13, SCC14

  DISABLED_ECU_UDS_MSG = (0x7D0, 0)

  def setUp(self):
    self.packer = CANPackerPanda("hyundai_kia_generic")
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_HYUNDAI, Panda.FLAG_HYUNDAI_LONG | Panda.FLAG_HYUNDAI_CAMERA_SCC)
    self.safety.init_tests()

  def _accel_msg(self, accel, aeb_req=False, aeb_decel=0, aeb_stop_req=False):
    values = {
      "aReqRaw": accel,
      "aReqValue": accel,
      "AEB_CmdAct": int(aeb_req),
      "AEB_StopReq": int(aeb_stop_req),
      "CR_VSM_DecCmd": aeb_decel,
    }
    return self.packer.make_can_msg_panda("SCC12", self.SCC_BUS, values)

  def _required_msgs(self):
    return [self._button_msg(0), self._speed_msg(0), self._torque_driver_msg(0), self._user_brake_msg(False), self._user_gas_msg(0)]

  def test_no_aeb_scc12(self):
    self.assertTrue(self._tx(self._accel_msg(0)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_req=True)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_decel=1.0)))
    self.assertFalse(self._tx(self._accel_msg(0, aeb_stop_req=True)))

  # no radar to keep disabled
  def test_tester_present_allowed(self):
    super().test_tester_present_allowed(ecu_disable=False)

  def test_disabled_ecu_alive(self):
    pass

  def test_accel_signals_checked_independently(self):
    self.safety.set_controls_allowed(True)
    for accel_raw, accel_val in ((0, 0), (0, 5), (5, 0), (0, -5), (-5, 0)):
      msg = self.packer.make_can_msg_panda("SCC12", 0, {"aReqRaw": accel_raw, "aReqValue": accel_val})
      self.assertEqual(accel_raw == accel_val, self._tx(msg))


if __name__ == "__main__":
  unittest.main()
