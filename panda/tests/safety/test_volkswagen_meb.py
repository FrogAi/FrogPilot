#!/usr/bin/env python3
import unittest
import numpy as np
from panda import Panda
from panda.tests.libpanda import libpanda_py
import panda.tests.safety.common as common
from panda.tests.safety.common import CANPackerPanda

MAX_ACCEL = 2.0
MIN_ACCEL = -3.5

# ACC_18.ACC_Anforderung_HMS
HMS_KEINE_ANFORDERUNG = 0
HMS_HALTEN = 1
HMS_ANFAHREN = 4
HMS_LOESEN_UEBER_RAMPE = 5

# ACC_18.ACC_Status_ACC
ACC_AKTIV_REGELT = 3
ACC_OVERRIDE = 4

# MEB message IDs
MSG_ESC_51 = 0xFC
MSG_Motor_51 = 0x10B
MSG_QFK_01 = 0x13D
MSG_ACC_18 = 0x14D
MSG_KLR_01 = 0x25D
MSG_TA_01 = 0x26B
MSG_ACC_19 = 0x300
MSG_HCA_03 = 0x303
MSG_LDW_02 = 0x397


class TestVolkswagenMebSafety(common.PandaCarSafetyTest, common.CurvatureSteeringSafetyTest):
  TX_MSGS = [[MSG_HCA_03, 0], [MSG_LDW_02, 0], [MSG_ACC_19, 0], [MSG_ACC_18, 0],
             [MSG_TA_01, 0], [MSG_KLR_01, 0], [MSG_KLR_01, 2]]
  STANDSTILL_THRESHOLD = 0
  FWD_BLACKLISTED_ADDRS = {0: [MSG_KLR_01],
                           2: [MSG_HCA_03, MSG_LDW_02, MSG_ACC_19, MSG_ACC_18, MSG_TA_01]}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}
  RELAY_MALFUNCTION_ADDRS = {0: (MSG_HCA_03, MSG_LDW_02, MSG_ACC_19, MSG_ACC_18, MSG_TA_01),
                             2: (MSG_KLR_01,)}

  CURVATURE_TO_CAN = 149253.7313
  LATERAL_FREQUENCY = 50  # Hz
  MAX_CURVATURE_CAN = 29105
  MAX_CURVATURE_TEST = 0.195
  MAX_POWER = 50
  POWER_STEP = 0.4

  ACCEL_OVERRIDE = 0
  INACTIVE_ACCEL = 3.01

  ALT_CRC_ADDRS = ()
  DBC = "vw_meb_generated"
  SAFETY_PARAM = 0

  cnt_curvature_cmd = 0

  def setUp(self):
    self.packer = CANPackerPanda(self.DBC)
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(Panda.SAFETY_VOLKSWAGEN_MEB, self.SAFETY_PARAM)
    self.safety.init_tests()

  def _speed_msg(self, speed):
    values = {f"{s}_Radgeschw": speed * 3.6 for s in ("VL", "VR", "HL", "HR")}
    return self.packer.make_can_msg_panda("ESC_51", 0, values)

  def _speed_msg_2(self, speed):
    values = {"ESP_v_Signal": speed * 3.6}
    return self.packer.make_can_msg_panda("ESP_21", 0, values)

  def _user_brake_msg(self, brake):
    values = {"MO_Fahrer_bremst": brake}
    return self.packer.make_can_msg_panda("Motor_14", 0, values)

  def _user_gas_msg(self, gas):
    values = {"Accel_Pedal_Pressure": 1 if gas else 0, "TSK_Status": 3}
    return self.packer.make_can_msg_panda("Motor_51", 0, values)

  def _curvature_meas_msg(self, curvature):
    values = {"Curvature": abs(curvature), "Curvature_VZ": curvature > 0}
    return self.packer.make_can_msg_panda("QFK_01", 0, values)

  def _curvature_cmd_msg(self, curvature, steer_req, power=50, increment_timer=True):
    if increment_timer:
      self.safety.set_timer(self.cnt_curvature_cmd * int(1e6 / self.LATERAL_FREQUENCY))
      self.__class__.cnt_curvature_cmd += 1
    values = {
      "Curvature": abs(curvature),
      "Curvature_VZ": curvature > 0,
      "RequestStatus": 4 if steer_req else 0,
      "Power": power,
    }
    return self.packer.make_can_msg_panda("HCA_03", 0, values)

  def _accel_msg(self, accel, hold_type=0, acc_status=0, acc_anfahren=0, acc_anhalten=0):
    values = {"ACC_Sollbeschleunigung_02": accel, "ACC_Anforderung_HMS": hold_type,
              "ACC_Status_ACC": acc_status, "ACC_Anfahren": acc_anfahren,
              "ACC_Anhalten": acc_anhalten}
    return self.packer.make_can_msg_panda("ACC_18", 0, values)

  def _tsk_status_msg(self, enable, main_switch=True):
    if main_switch:
      tsk_status = 3 if enable else 2
    else:
      tsk_status = 0
    values = {"TSK_Status": tsk_status}
    return self.packer.make_can_msg_panda("Motor_51", 0, values)

  def _pcm_status_msg(self, enable):
    return self._tsk_status_msg(enable)

  def _torque_driver_msg(self, torque):
    values = {"EPS_Lenkmoment": abs(torque), "EPS_VZ_Lenkmoment": torque < 0}
    return self.packer.make_can_msg_panda("LH_EPS_03", 0, values)

  def _button_msg(self, cancel=0, resume=0, _set=0, travel_assist=0):
    values = {"GRA_Abbrechen": cancel, "GRA_Tip_Setzen": _set, "GRA_Tip_Wiederaufnahme": resume, "GRA_TravelAssist": travel_assist}
    return self.packer.make_can_msg_panda("GRA_ACC_01", 0, values)

  # stock cruise controls are entirely bypassed under openpilot longitudinal control
  def test_disable_control_allowed_from_cruise(self):
    pass

  def test_enable_control_allowed_from_cruise(self):
    pass

  def test_cruise_engaged_prev(self):
    pass

  def test_curvature_measurements(self):
    for curvature in (0.15, -0.1, 0, 0, 0, 0):
      self._rx(self._curvature_meas_msg(curvature))

    self.assertEqual(int(-0.1 * self.CURVATURE_TO_CAN), self.safety.get_curvature_meas_min())
    self.assertEqual(int(0.15 * self.CURVATURE_TO_CAN), self.safety.get_curvature_meas_max())

    self._rx(self._curvature_meas_msg(0))
    self.assertEqual(0, self.safety.get_curvature_meas_max())
    self.assertEqual(int(-0.1 * self.CURVATURE_TO_CAN), self.safety.get_curvature_meas_min())

    self._rx(self._curvature_meas_msg(0))
    self.assertEqual(0, self.safety.get_curvature_meas_max())
    self.assertEqual(0, self.safety.get_curvature_meas_min())

  def test_max_curvature(self):
    for curvature_can, should_tx in ((self.MAX_CURVATURE_CAN, True), (self.MAX_CURVATURE_CAN + 1, False)):
      for sign in (1, -1):
        self._reset_speed_measurement(0)
        self.safety.set_controls_allowed(True)
        self.safety.set_desired_curvature_last(self.MAX_CURVATURE_CAN * sign)
        self.assertEqual(should_tx, self._tx(self._curvature_cmd_msg(curvature_can * sign / self.CURVATURE_TO_CAN, True)), (curvature_can, sign))

  def test_steer_request_status(self):
    for request_status in range(16):
      self.safety.set_controls_allowed(True)
      msg = self.packer.make_can_msg_panda("HCA_03", 0, {"Power": self.MAX_POWER, "RequestStatus": request_status})
      self.assertEqual(request_status == 4, self._tx(msg), request_status)

  def test_tx_buses(self):
    values = {"ACC_Sollbeschleunigung_02": self.INACTIVE_ACCEL}
    for addr in {addr for addr, _ in self.TX_MSGS}:
      for bus in range(3):
        self.assertEqual([addr, bus] in self.TX_MSGS, self._tx(self.packer.make_can_msg_panda(addr, bus, values)), (hex(addr), bus))

  def test_torque_driver_measurements(self):
    for torque in (100, -250, 0, 0, 0, 0):
      self._rx(self._torque_driver_msg(torque))

    self.assertEqual(-250, self.safety.get_torque_driver_min())
    self.assertEqual(100, self.safety.get_torque_driver_max())

  def test_main_switch_off_disables_controls(self):
    for tsk_status in range(8):
      self.safety.set_controls_allowed(True)
      self._rx(self.packer.make_can_msg_panda("Motor_51", 0, {"TSK_Status": tsk_status}))
      self.assertEqual(tsk_status in (2, 3, 4, 5), self.safety.get_controls_allowed(), tsk_status)

  def test_set_and_resume_buttons(self):
    for button in ["set", "resume"]:
      # ACC main switch must be on, engage on falling edge
      self.safety.set_controls_allowed(0)
      self._rx(self._tsk_status_msg(False, main_switch=False))
      self._rx(self._button_msg(_set=(button == "set"), resume=(button == "resume")))
      self._rx(self._button_msg())
      self.assertFalse(self.safety.get_controls_allowed(), f"controls allowed on {button} with main switch off")
      self._rx(self._tsk_status_msg(False, main_switch=True))
      self._rx(self._button_msg(_set=(button == "set"), resume=(button == "resume")))
      self.assertFalse(self.safety.get_controls_allowed(), f"controls allowed on {button} rising edge")
      self._rx(self._button_msg())
      self.assertTrue(self.safety.get_controls_allowed(), f"controls not allowed on {button} falling edge")

  def test_travel_assist_button(self):
    # Same as SET, and one button with it: engage once both are let go, with the ACC main switch on
    self.safety.set_safety_hooks(Panda.SAFETY_VOLKSWAGEN_MEB, self.SAFETY_PARAM | Panda.FLAG_VOLKSWAGEN_MEB_TRAVEL_ASSIST_BUTTON)
    for main_switch in (False, True):
      for buttons in (((0, 1), (0, 1)), ((1, 0), (1, 1), (0, 1))):
        self.safety.set_controls_allowed(False)
        self._rx(self._tsk_status_msg(False, main_switch=main_switch))
        for _set, travel_assist in buttons:
          self._rx(self._button_msg(_set=_set, travel_assist=travel_assist))
          self.assertFalse(self.safety.get_controls_allowed(), (main_switch, buttons))
        self._rx(self._button_msg())
        self.assertEqual(main_switch, self.safety.get_controls_allowed(), (main_switch, buttons))

    # Cancel wins
    self._rx(self._button_msg(cancel=1, travel_assist=1))
    self._rx(self._button_msg(cancel=1))
    self.assertFalse(self.safety.get_controls_allowed())
    self._rx(self._button_msg())
    self.assertFalse(self.safety.get_controls_allowed())

  def test_travel_assist_button_without_flag(self):
    # Only SET counts, held together with Travel Assist or not
    self._rx(self._tsk_status_msg(False, main_switch=True))
    for _set, travel_assist, allowed in ((0, 1, False), (0, 0, False), (1, 1, False), (0, 1, True)):
      self._rx(self._button_msg(_set=_set, travel_assist=travel_assist))
      self.assertEqual(allowed, self.safety.get_controls_allowed(), (_set, travel_assist))

  def test_init_resets_buttons(self):
    # a button held as the safety mode starts must be pressed again to engage
    for button in ["set", "resume"]:
      self._rx(self._button_msg(_set=(button == "set"), resume=(button == "resume")))
      self._reset_safety_hooks()
      self._rx(self._tsk_status_msg(False, main_switch=True))
      self._rx(self._button_msg())
      self.assertFalse(self.safety.get_controls_allowed(), button)

  def test_init_resets_curvature(self):
    self._rx(self._curvature_meas_msg(0.1))
    self._reset_safety_hooks()
    self.assertEqual(0, self.safety.get_curvature_meas_max())

  def test_light_gas(self):
    self._rx(self.packer.make_can_msg_panda("Motor_51", 0, {"Accel_Pedal_Pressure": 0.4}))
    self.assertTrue(self.safety.get_gas_pressed_prev())

  def test_reengage_resets_heartbeat_mismatches(self):
    self._rx(self._tsk_status_msg(False, main_switch=True))
    for button in ["set", "resume"]:
      self.safety.set_controls_allowed(1)
      self.safety.set_heartbeat_engaged_mismatches(2)
      self._rx(self._button_msg(_set=(button == "set"), resume=(button == "resume")))
      self._rx(self._button_msg())
      self.assertEqual(0, self.safety.get_heartbeat_engaged_mismatches())

  def test_cancel_button(self):
    # Disable on rising edge of cancel button
    self._rx(self._tsk_status_msg(False, main_switch=True))
    self.safety.set_controls_allowed(1)
    self._rx(self._button_msg(cancel=True))
    self.assertFalse(self.safety.get_controls_allowed(), "controls allowed after cancel")

  def test_accel_safety_check(self):
    for controls_allowed in [True, False]:
      # enforce we don't skip over 0 or inactive accel
      for accel in np.concatenate((np.arange(MIN_ACCEL - 2, MAX_ACCEL + 2, 0.005), [0, self.INACTIVE_ACCEL])):
        accel = round(accel, 3)  # floats might not hit exact boundary conditions without rounding
        is_inactive_accel = accel == self.INACTIVE_ACCEL
        send = (controls_allowed and MIN_ACCEL <= accel <= MAX_ACCEL) or is_inactive_accel
        self.safety.set_controls_allowed(controls_allowed)
        self.assertEqual(send, self._tx(self._accel_msg(accel)), (controls_allowed, accel))

  def test_accel_override_with_gas(self):
    self.safety.set_alternative_experience(common.ALTERNATIVE_EXPERIENCE.DISABLE_DISENGAGE_ON_GAS)
    self._rx(self._user_gas_msg(1))
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._accel_msg(self.ACCEL_OVERRIDE)))
    self.assertFalse(self._tx(self._accel_msg(MAX_ACCEL)))

  def test_hold_type_safety_check(self):
    # PARKEN engages the EPB and HALTEN holds the car, both with ACC disengaged. KEINE_ANFORDERUNG and
    # LOESEN_UEBER_RAMPE stay unconditional, the disengage ramp sends the latter once disallowed
    for controls_allowed in (True, False):
      for hold_type in range(8):
        self.safety.set_controls_allowed(controls_allowed)
        send = (hold_type in (HMS_KEINE_ANFORDERUNG, HMS_LOESEN_UEBER_RAMPE) or
                (controls_allowed and hold_type in (HMS_HALTEN, HMS_ANFAHREN)))
        self.assertEqual(send, self._tx(self._accel_msg(self.INACTIVE_ACCEL, hold_type=hold_type)))

  def test_drive_off_and_hold_request_safety_check(self):
    # ACC_Anfahren and ACC_Anhalten carry the same drive off and hold requests as the hold type
    for controls_allowed in (True, False):
      for acc_anfahren in (0, 1):
        for acc_anhalten in (0, 1):
          self.safety.set_controls_allowed(controls_allowed)
          send = controls_allowed or not (acc_anfahren or acc_anhalten)
          self.assertEqual(send, self._tx(self._accel_msg(self.INACTIVE_ACCEL, acc_anfahren=acc_anfahren,
                                                          acc_anhalten=acc_anhalten)))

  def test_acc_status_safety_check(self):
    # claiming ACC_AKTIV_REGELT or ACC_OVERRIDE is what makes the drivetrain act on our requests.
    # standby, off and the fault state stay available for the HUD with controls disallowed
    for controls_allowed in (True, False):
      for acc_status in range(8):
        self.safety.set_controls_allowed(controls_allowed)
        send = controls_allowed or acc_status not in (ACC_AKTIV_REGELT, ACC_OVERRIDE)
        self.assertEqual(send, self._tx(self._accel_msg(self.INACTIVE_ACCEL, acc_status=acc_status)))

  def test_required_msgs(self):
    self._check_required_msgs([self._speed_msg(0), self._speed_msg_2(0), self._user_brake_msg(0), self._user_gas_msg(0),
                               self._curvature_meas_msg(0), self._torque_driver_msg(0), self._button_msg()])

  def test_rx_checksum(self):
    # the parser and the safety agree on every CRC, a gen 2 car may use either of two for some messages
    rx_checks, _ = common.safety_config_lists(self.safety)
    for (addr, bus, length, check_checksum, _, _, _), in rx_checks:
      self.assertTrue(check_checksum, hex(addr))

      valid_crcs = 0
      for counter in range(16):
        for crc in range(256):
          dat = self.packer.make_can_msg(addr, bus, {"CHECKSUM": crc, "COUNTER": counter})[2]
          self.assertEqual(length, len(dat), hex(addr))
          valid = dat[0] == crc
          valid_crcs += valid

          self._reset_safety_hooks()
          self.safety.set_controls_allowed(True)
          self.assertEqual(valid, self._rx(common.make_msg(bus, addr, length, bytes([crc]) + dat[1:])), (hex(addr), counter, crc))
          if not valid:
            self.assertFalse(self.safety.get_controls_allowed(), (hex(addr), counter, crc))

      self.assertEqual(addr in self.ALT_CRC_ADDRS, valid_crcs > 16, hex(addr))

  def test_rx_counter(self):
    rx_checks, _ = common.safety_config_lists(self.safety)
    for (addr, bus, _, _, _, _, _), in rx_checks:
      self._reset_safety_hooks()
      for counter in range(17):
        self.assertTrue(self._rx(self.packer.make_can_msg_panda(addr, bus, {"COUNTER": counter % 16})), (hex(addr), counter))

      self.safety.set_controls_allowed(True)
      for i in range(common.MAX_WRONG_COUNTERS):
        self.assertEqual(i < common.MAX_WRONG_COUNTERS - 1, self._rx(self.packer.make_can_msg_panda(addr, bus, {"COUNTER": 0})), (hex(addr), i))
      self.assertFalse(self.safety.get_controls_allowed())


class TestVolkswagenMebGen2Safety(TestVolkswagenMebSafety):
  ALT_CRC_ADDRS = (MSG_ESC_51, MSG_Motor_51, MSG_QFK_01)
  DBC = "vw_meb_2024_generated"
  SAFETY_PARAM = Panda.FLAG_VOLKSWAGEN_MEB_ALT_CRC


class TestVolkswagenIgnition(unittest.TestCase):
  # older Volkswagens send the same message, with other names for its counter
  COUNTERS = {"vw_meb_generated": "Klemmen_Status_01_BZ", "vw_mqb_2010": "COUNTER"}

  def _ignition_msg(self, dbc, counter, bus=0, **values):
    return CANPackerPanda(dbc).make_can_msg_panda("Klemmen_Status_01", bus, {self.COUNTERS[dbc]: counter % 16, **values})

  def _check_ignition(self, msg, read, ignition):
    # each message read resets the panda's ignition timeout
    safety = libpanda_py.libpanda
    safety.set_ignition_can_cnt(2)
    safety.ignition_can_hook(msg)
    self.assertEqual(read, safety.get_ignition_can_cnt() == 0)
    self.assertEqual(ignition, safety.get_ignition_can())

  def _start_with(self, dbc, ignition):
    for counter in (14, 15):
      libpanda_py.libpanda.ignition_can_hook(self._ignition_msg(dbc, counter, ZAS_Kl_15=ignition))
    self.assertEqual(ignition, libpanda_py.libpanda.get_ignition_can())

  def test_ignition(self):
    for dbc in self.COUNTERS:
      self._start_with(dbc, False)
      for counter in range(33):
        ignition = counter % 3 == 0
        self._check_ignition(self._ignition_msg(dbc, counter, ZAS_Kl_15=ignition), True, ignition)

  def test_key_in_without_ignition(self):
    for dbc in self.COUNTERS:
      self._start_with(dbc, False)
      self._check_ignition(self._ignition_msg(dbc, 0, ZAS_Kl_S=1, ZAS_Kl_X=1), True, False)

  def test_other_messages_ignored(self):
    for dbc in self.COUNTERS:
      for ignition in (True, False):
        self._start_with(dbc, ignition)

        # another bus and another length
        for bus in (1, 2):
          self._check_ignition(self._ignition_msg(dbc, 0, bus, ZAS_Kl_15=not ignition), False, ignition)
        self._check_ignition(common.make_msg(0, 0x3C0, 8, bytes([0, 0, 2 * (not ignition), 0, 0, 0, 0, 0])), False, ignition)

        # a repeated and a skipped counter, then the one that follows
        for counter in (15, 1):
          self._check_ignition(self._ignition_msg(dbc, counter, ZAS_Kl_15=not ignition), False, ignition)
        self._check_ignition(self._ignition_msg(dbc, 2, ZAS_Kl_15=not ignition), True, not ignition)


if __name__ == "__main__":
  unittest.main()
