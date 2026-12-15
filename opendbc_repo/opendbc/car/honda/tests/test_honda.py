import unittest
from unittest.mock import Mock, patch

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, car_helpers, gen_empty_fingerprint, structs
from opendbc.car.can_definitions import CanData
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.fw_versions import match_fw_to_car
from opendbc.car.honda.hondacan import CanBus, create_acc_commands, create_brake_command, honda_checksum
from opendbc.car.honda.interface import CarInterface
from opendbc.car.honda.radar_interface import RadarInterface
from opendbc.car.honda.values import CAR, DBC, CruiseButtons, HondaFlags, HondaSafetyFlags
from opendbc.car.vin import VIN_UNKNOWN


class TestHondaFingerprint(unittest.TestCase):
  def test_tja_bosch_only(self):
    for car_model in CAR:
      if car_model.config.flags & HondaFlags.BOSCH_TJA_CONTROL:
        assert car_model.config.flags & HondaFlags.BOSCH, "Nidec car found with TJA control"


class TestHondaRadarlessBraking(unittest.TestCase):
  def _brake_assist(self, car, flags, accel, stopping_counter):
    CP = structs.CarParams(carFingerprint=car, flags=int(car.config.flags | flags), safetyConfigs=[structs.CarParams.SafetyConfig()])
    dbc = DBC[car][Bus.pt]
    commands = create_acc_commands(CANPacker(dbc), CanBus(CP), True, True, accel, 0, stopping_counter, CP)
    parser = CANParser(dbc, [("ACC_CONTROL", 0)], commands[0][2])
    parser.update([(1, commands)])
    return bool(parser.vl["ACC_CONTROL"]["COMPUTER_BRAKE_ASSIST"])

  def test_brake_assist(self):
    radarless = [car for car in CAR if car.config.flags & HondaFlags.BOSCH_RADARLESS]
    assert CAR.HONDA_CIVIC_2022 in radarless and CAR.ACURA_ADX in radarless

    for car in radarless:
      for flags in (HondaFlags(0), HondaFlags.HYBRID, HondaFlags.BOSCH_ALT_BRAKE):
        with self.subTest(car=car, flags=flags):
          stock_car = car.removesuffix("_MODIFIED")
          while_braking = stock_car == CAR.ACURA_ADX or (stock_car == CAR.HONDA_CIVIC_2022 and flags == HondaFlags.HYBRID)
          assert self._brake_assist(car, flags, -2.0, 0) == while_braking
          assert self._brake_assist(car, flags, -2.0, 1) == while_braking
          assert not self._brake_assist(car, flags, 1.0, 0)
          assert self._brake_assist(car, flags, -2.0, 201)


class TestHondaOdysseyRC5(unittest.TestCase):
  def _get_interface(self, address, dat):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.HONDA_ODYSSEY_RC5))
    for i in range(2):
      CS = CI.update([(int(i * 1e8), [CanData(address, dat, 0)])])
    return CI, CS

  def test_button_press_copies_message(self):
    dat = bytearray(b"\x1f\xff\xff\xff\xff\xff\xff\xc0")
    dat[7] |= honda_checksum(0x1A6, None, dat)
    CI, CS = self._get_interface(0x1A6, bytes(dat))
    self.assertTrue(CS.cruiseState.available)

    for control, button in (("cancel", CruiseButtons.CANCEL), ("resume", CruiseButtons.RES_ACCEL)):
      with self.subTest(control=control):
        CC = structs.CarControl(cruiseControl=structs.CarControl.CruiseControl(**{control: True}))
        _, can_sends = CI.apply(CC.as_reader(), 0)

        presses = [(sent, bus) for address, sent, bus in can_sends if address == 0x1A6]
        self.assertEqual(len(presses), 1)
        sent, bus = presses[0]
        self.assertEqual(bus, 2)
        self.assertEqual(sent[0], button << 5 | 0x1f)
        self.assertEqual(sent[1:7], dat[1:7])
        self.assertEqual(sent[7] & 0xcf, 0xc0 | honda_checksum(0x1A6, None, sent))

  def test_parking_brake(self):
    packer = CANPacker(DBC[CAR.HONDA_ODYSSEY_RC5][Bus.pt])
    for message, values, parking_brake in (("SCM_BUTTONS", {"PARKING_BRAKE_ON": 1}, False), ("EPB_STATUS", {"EPB_STATE": 3}, True)):
      with self.subTest(message=message):
        address, dat, _ = packer.make_can_msg(message, 0, values)
        _, CS = self._get_interface(address, dat)
        self.assertEqual(CS.parkingBrake, parking_brake)


class TestHondaNidecHybrid(unittest.TestCase):
  def _get_params(self, flags, car=CAR.HONDA_ODYSSEY_TWN):
    CP = CarInterface.get_non_essential_params(car)
    CP.flags |= flags.value
    return CP

  def _get_car_state(self, flags, bus, message, values):
    CI = CarInterface(self._get_params(flags))
    packer = CANPacker(DBC[CI.CP.carFingerprint][Bus.pt])
    for i in range(3):
      CS = CI.update([(int(i * 1e8), [CanData(*packer.make_can_msg(message, bus, values))])])
    return CS

  def test_brake_command(self):
    cases = (
      (CAR.ACURA_RLX, HondaFlags(0), 0, 100),
      (CAR.HONDA_ODYSSEY_TWN, HondaFlags(0), 100, 0),
      (CAR.HONDA_ODYSSEY_TWN, HondaFlags.HYBRID, 0, 100),
    )
    for car, flags, brake, brake_hybrid in cases:
      with self.subTest(car=car, flags=flags):
        CP = self._get_params(flags, car)
        dbc = DBC[CP.carFingerprint][Bus.pt]
        command = create_brake_command(CANPacker(dbc), CanBus(CP), 100, True, True, False, False, CP, {"CHIME": 0})
        parser = CANParser(dbc, [("BRAKE_COMMAND", 0)], 0)
        parser.update([(1, [command])])

        values = parser.vl["BRAKE_COMMAND"]
        self.assertEqual((values["COMPUTER_BRAKE"], values["COMPUTER_BRAKE_HYBRID"]), (brake, brake_hybrid))
        self.assertEqual((values["BRAKE_PUMP_REQUEST"], values["BRAKE_PUMP_REQUEST_HYBRID"]), (brake > 0, brake_hybrid > 0))

  def test_brake_hold(self):
    cases = (
      (HondaFlags(0), "VSA_STATUS"),
      (HondaFlags.HYBRID, "VSA_STATUS"),
      (HondaFlags.HYBRID | HondaFlags.HYBRID_ALT_BRAKEHOLD, "BRAKE_HOLD_HYBRID_ALT"),
    )
    for flags, expected_message in cases:
      for message in ("BRAKE_HOLD_HYBRID_ALT", "VSA_STATUS"):
        with self.subTest(flags=flags, message=message):
          CS = self._get_car_state(flags, 0, message, {"BRAKE_HOLD_ACTIVE": 1})
          self.assertEqual(CS.brakeHoldActive, message == expected_message)

  def test_stock_aeb(self):
    for flags, expected_signal in ((HondaFlags(0), "COMPUTER_BRAKE"), (HondaFlags.HYBRID, "COMPUTER_BRAKE_HYBRID")):
      for signal in ("COMPUTER_BRAKE", "COMPUTER_BRAKE_HYBRID"):
        with self.subTest(flags=flags, signal=signal):
          CS = self._get_car_state(flags, 2, "BRAKE_COMMAND", {"AEB_REQ_1": 1, signal: 100})
          self.assertEqual(CS.stockAeb, signal == expected_signal)


class TestHondaInterface(unittest.TestCase):
  def get_params(self, car, *messages, alpha_long=False, docs=False, is_release=False):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = dict.fromkeys(messages, 8)
    return CarInterface.get_params(car, fingerprint, [], alpha_long, is_release, docs)

  def get_car_params(self, car, vin, car_fw=(), is_release=False, source=structs.CarParams.FingerprintSource.fw):
    fingerprinted = (car, gen_empty_fingerprint(), vin, list(car_fw), source, True)
    with patch.object(car_helpers, "fingerprint", return_value=fingerprinted):
      return car_helpers.get_car(Mock(), Mock(), Mock(), False, is_release).CP

  def test_min_enable_speed_manual(self):
    self.assertAlmostEqual(self.get_params(CAR.HONDA_CIVIC_2022).minEnableSpeed, 25.51 * CV.MPH_TO_MS, places=4)
    for params in (self.get_params(CAR.HONDA_CIVIC_2022, 0x191), self.get_params(CAR.HONDA_CIVIC_2022, alpha_long=True),
                   self.get_params(CAR.HONDA_CIVIC_2022, docs=True)):
      self.assertEqual(params.minEnableSpeed, -1)

  def test_gearbox_message(self):
    for car in (CAR.ACURA_RDX, CAR.HONDA_CRV_SA):
      with self.subTest(car=car):
        self.assertEqual(self.get_params(car, 0x188).transmissionType, "automatic")
        self.assertEqual(self.get_params(car).transmissionType, "manual")

    self.assertEqual(self.get_params(CAR.HONDA_CIVIC_2022, 0x188).transmissionType, "manual")

  def test_min_enable_speed_fit(self):
    self.assertAlmostEqual(self.get_params(CAR.HONDA_FIT_4G, 0x191).minEnableSpeed, 30 * CV.KPH_TO_MS, places=4)
    self.assertEqual(self.get_params(CAR.HONDA_FIT_4G, 0x191, alpha_long=True).minEnableSpeed, -1)

  def test_nidec_hybrid(self):
    cases = (
      # car, messages, hybrid brake, alternate brake hold
      (CAR.ACURA_RLX, (), True, False),
      (CAR.HONDA_ODYSSEY_TWN, (), False, False),
      (CAR.HONDA_ODYSSEY_TWN, (0x223,), False, False),
      (CAR.HONDA_ODYSSEY_TWN, (0x184,), True, False),
      (CAR.HONDA_ODYSSEY_TWN, (0x184, 0x223), True, True),
      (CAR.HONDA_CIVIC_2022, (0x184, 0x223), False, False),

      # FrogPilot variables
      (CAR.HONDA_CLARITY, (0x223,), True, True),
    )
    for car, messages, hybrid_brake, alt_brakehold in cases:
      with self.subTest(car=car, messages=messages):
        CP = self.get_params(car, *messages)
        self.assertEqual(bool(CP.safetyConfigs[0].safetyParam & HondaSafetyFlags.NIDEC_HYBRID), hybrid_brake)
        self.assertEqual(bool(CP.flags & HondaFlags.HYBRID_ALT_BRAKEHOLD), alt_brakehold)

  def test_keeps_its_own_cruise(self):
    for car in (CAR.ACURA_INTEGRA, CAR.HONDA_NVAN, CAR.HONDA_ODYSSEY_RC5):
      with self.subTest(car=car):
        CP = self.get_params(car, alpha_long=True)
        self.assertFalse(CP.alphaLongitudinalAvailable)
        self.assertFalse(CP.openpilotLongitudinalControl)

  def test_no_engine_data(self):
    for car, no_engine_data in ((CAR.ACURA_INTEGRA, True), (CAR.HONDA_CIVIC_2022, False)):
      with self.subTest(car=car):
        self.assertEqual(bool(self.get_params(car).safetyConfigs[0].safetyParam & HondaSafetyFlags.NO_ENGINE_DATA), no_engine_data)

  def test_rdx_model_year(self):
    # 2022 to 2026, then a VIN that couldn't be read
    for year_code, steers_on_release in (("N", True), ("P", True), ("R", True), ("S", False), ("T", True), ("0", True)):
      with self.subTest(year_code=year_code):
        vin = VIN_UNKNOWN[:9] + year_code + VIN_UNKNOWN[10:]
        self.assertEqual(self.get_car_params(CAR.ACURA_RDX_3G_MMR, vin, is_release=True).dashcamOnly, not steers_on_release)
        self.assertFalse(self.get_car_params(CAR.ACURA_RDX_3G_MMR, vin).dashcamOnly)

        modified_eps = [structs.CarParams.CarFw(ecu="eps", fwVersion=b"39990-TJB,A030\x00\x00")]
        self.assertTrue(self.get_car_params(CAR.ACURA_RDX_3G_MMR, vin, car_fw=modified_eps, is_release=True).dashcamOnly)

    for car in CAR:
      if car != CAR.ACURA_RDX_3G_MMR:
        with self.subTest(car=car):
          self.assertEqual(self.get_car_params(car, VIN_UNKNOWN, is_release=True).dashcamOnly, self.get_params(car, is_release=True).dashcamOnly)

  def test_stop_and_go_nidec(self):
    for car, stop_and_go in ((CAR.ACURA_RLX, True), (CAR.HONDA_CIVIC, True), (CAR.HONDA_CLARITY, True), (CAR.HONDA_ODYSSEY_TWN, False)):
      with self.subTest(car=car):
        CP = self.get_params(car, 0x1A3)
        self.assertEqual(CP.autoResumeSng, stop_and_go)
        self.assertEqual(CP.minEnableSpeed < 0, stop_and_go)

  def test_untested_parts(self):
    cases = (
      # car, parts, steers on a release
      (CAR.HONDA_CIVIC_BOSCH, ((0x18da28f1, b'57114-TBF-L130\x00\x00'), (0x18dab0f1, b'36802-TBJ-A020\x00\x00'),
                               (0x18daeff1, b'38897-TBA-A110\x00\x00')), True),
      (CAR.HONDA_CIVIC_BOSCH, ((0x18da28f1, b'57114-TBF-L130\x00\x00'), (0x18da53f1, b'77959-TBF-A030\x00\x00'),
                               (0x18daeff1, b'38897-TBA-A110\x00\x00')), True),
      (CAR.HONDA_CIVIC_BOSCH, ((0x18da28f1, b'57114-TBF-L130\x00\x00'), (0x18da53f1, b'77959-TBF-A030\x00\x00')), False),
      (CAR.HONDA_CIVIC_BOSCH, ((0x18da30f1, b'39990-TBF-A610\x00\x00'), (0x18da53f1, b'77959-TBF-A030\x00\x00'),
                               (0x18dab0f1, b'36802-TBJ-A020\x00\x00'), (0x18dab5f1, b'36161-TBJ-A020\x00\x00')), False),
      (CAR.HONDA_E_ADVANCE, ((0x18dab0f1, b'36802-TYF-E050\x00\x00'), (0x18dab5f1, b'36161-TYF-E020\x00\x00')), True),
      (CAR.HONDA_E_ADVANCE, ((0x18dab0f1, b'36802-TYF-J020\x00\x00'), (0x18dab5f1, b'36161-TYF-J020\x00\x00')), False),
      # already recognized as the other Honda e by two parts
      (CAR.HONDA_E_ADVANCE, ((0x18dab0f1, b'36802-TYF-J020\x00\x00'), (0x18dab5f1, b'36161-TYF-J020\x00\x00'),
                             (0x18da53f1, b'77959-TYF-G430\x00\x00'), (0x18daeff1, b'38897-TYF-E140\x00\x00')), True),
    )
    for car, parts, steers_on_release in cases:
      with self.subTest(car=car, parts=parts):
        car_fw = [structs.CarParams.CarFw(address=address, brand="honda", fwVersion=version) for address, version in parts]
        self.assertEqual(match_fw_to_car(car_fw, VIN_UNKNOWN, log=False)[1], {car})
        self.assertEqual(self.get_car_params(car, VIN_UNKNOWN, car_fw, is_release=True).dashcamOnly, not steers_on_release)
        self.assertFalse(self.get_car_params(car, VIN_UNKNOWN, car_fw).dashcamOnly)

        # picked by hand
        self.assertFalse(self.get_car_params(car, VIN_UNKNOWN, car_fw, is_release=True, source=structs.CarParams.FingerprintSource.fixed).dashcamOnly)

  # FrogPilot variables
  def test_city_radar(self):
    car_fw = [structs.CarParams.CarFw(address=0x18dab0f1, brand="honda", fwVersion=b"8S102-T14-P020\x00\x00")]

    self.assertEqual(match_fw_to_car(car_fw, VIN_UNKNOWN, log=False), (True, {CAR.HONDA_CITY_7G_MMR}))

  def test_clarity_firmware(self):
    for eps_version, factory_eps in ((b"39990-TRW-A020\x00\x00", True), (b"39990,TRW,A020\x00\x00", False)):
      with self.subTest(eps_version=eps_version):
        parts = ((0x18da30f1, "eps", eps_version), (0x18da53f1, "srs", b"77959-TRW-A210\x00\x00"), (0x18da28f1, "vsa", b"57114-TRW-A010\x00\x00"))

        car_fw = [structs.CarParams.CarFw(address=address, brand="honda", ecu=ecu, fwVersion=version) for address, ecu, version in parts]

        self.assertEqual(match_fw_to_car(car_fw, VIN_UNKNOWN, log=False), (True, {CAR.HONDA_CLARITY}))
        self.assertEqual(self.get_car_params(CAR.HONDA_CLARITY, VIN_UNKNOWN, car_fw, is_release=True).dashcamOnly, not factory_eps)


class TestHondaRadarInterface(unittest.TestCase):
  def test_nidec_radar_state(self):
    CP = CarInterface.get_non_essential_params(CAR.HONDA_ODYSSEY)
    RI = RadarInterface(CP)
    packer = CANPacker(DBC[CP.carFingerprint][Bus.radar])
    track_msgs = [packer.make_can_msg(addr, 1, {'LONG_DIST': 255.5}) for addr in list(range(0x430, 0x43A)) + list(range(0x440, 0x446))]

    cases = (
      # (RADAR_STATE, radarFault, wrongConfig, radarUnavailableTemporary)
      (0x79, False, False, False),
      (0x68, False, False, True),
      (0x6E, False, False, True),
      (0x79, False, False, False),
      (0x69, True, True, False),
      (0x00, True, False, False),
      (0x79, False, False, False),
    )
    for radar_state, fault, wrong_config, temp_unavailable in cases:
      diag_msg = packer.make_can_msg('RADAR_DIAGNOSTIC', 1, {'RADAR_STATE': radar_state})
      ret = RI.update([(0, [diag_msg, *track_msgs])])
      assert ret is not None
      assert not ret.errors.canError
      assert ret.errors.radarFault == fault, hex(radar_state)
      assert ret.errors.wrongConfig == wrong_config, hex(radar_state)
      assert ret.errors.radarUnavailableTemporary == temp_unavailable, hex(radar_state)


class TestHondaBoschLong(unittest.TestCase):
  def _get_interface(self, car, hybrid=False):
    CP = CarInterface.get_params(car, gen_empty_fingerprint(), [], True, False, False)
    if hybrid:
      CP.flags |= HondaFlags.HYBRID.value
    CI = CarInterface(CP)
    CI.update([])
    return CI

  def _get_acc_control(self, CI, accel, v_ego):
    CI.CS.out = structs.CarState(vEgo=v_ego)
    CC = structs.CarControl(enabled=True, longActive=True, actuators={"accel": accel, "longControlState": "pid"}).as_reader()
    # sent every other frame
    can_sends = CI.apply(CC, 0)[1] + CI.apply(CC, 0)[1]

    parser = CANParser(DBC[CI.CP.carFingerprint][Bus.pt], [("ACC_CONTROL", 0)], CanBus(CI.CP).pt)
    parser.update([(1, can_sends)])
    return parser.vl["ACC_CONTROL"]

  def test_full_stop(self):
    CI = self._get_interface(CAR.HONDA_ACCORD, hybrid=True)
    cases = (
      # request, speed, sent, braking
      (0.0, 0.5, 0.0, False),
      (-0.04, 0.5, -0.42, True),
      (-0.11, 0.5, -1.0, True),
      (-2.0, 0.5, -2.0, True),
      (-0.5, 2.0, -0.75, True),
      (-0.5, 3.0, -0.5, True),
    )
    for accel, v_ego, sent, braking in cases:
      with self.subTest(accel=accel, v_ego=v_ego):
        acc_control = self._get_acc_control(CI, accel, v_ego)
        self.assertAlmostEqual(acc_control["ACCEL_COMMAND"], sent, places=5)
        self.assertEqual(acc_control["BRAKE_REQUEST"], braking)
        self.assertEqual(acc_control["GAS_COMMAND"] == -30000, braking)

  def test_full_stop_only_accord_hybrid(self):
    for car, hybrid in ((CAR.HONDA_ACCORD, False), (CAR.HONDA_CRV_HYBRID, True)):
      with self.subTest(car=car):
        acc_control = self._get_acc_control(self._get_interface(car, hybrid), -0.5, 0.5)
        self.assertAlmostEqual(acc_control["ACCEL_COMMAND"], -0.5, places=5)


class TestHondaHud(unittest.TestCase):
  def test_lane_lines(self):
    states = (
      # engaged, steering, too slow for the car, dashed, solid
      (False, False, False, False, False),
      (False, True, False, False, True),
      (True, False, False, True, False),
      (True, True, False, False, True),
      (True, True, True, True, False),
    )
    for car in (CAR.HONDA_CIVIC, CAR.HONDA_INSIGHT, CAR.ACURA_RDX_3G_MMR, CAR.HONDA_CIVIC_2022):
      for enabled, lat_active, too_slow, dashed, solid in states:
        with self.subTest(car=car, enabled=enabled, lat_active=lat_active, too_slow=too_slow):
          CI = CarInterface(CarInterface.get_params(car, gen_empty_fingerprint(), [], True, False, False))
          CI.update([])
          packer, bus = CANPacker(DBC[car][Bus.pt]), CanBus(CI.CP).pt
          CI.update([(1, [CanData(*packer.make_can_msg("SCM_FEEDBACK", bus, {"MAIN_ON": 1})),
                          CanData(*packer.make_can_msg("STEER_STATUS", bus, {"STEER_STATUS": 3 * too_slow}))])])
          CC = structs.CarControl(enabled=enabled, latActive=lat_active, hudControl={"lanesVisible": enabled})

          parser = CANParser(DBC[car][Bus.pt], [("LKAS_HUD", 0)], CanBus(CI.CP).lkas)
          parser.update([(1, CI.apply(CC.as_reader(), 0)[1])])
          if CI.CP.flags & HondaFlags.BOSCH_RADARLESS:
            # these draw the lanes with LANE_LINES
            dashed = solid = enabled
          self.assertEqual(parser.vl["LKAS_HUD"]["DASHED_LANES"], dashed)
          self.assertEqual(parser.vl["LKAS_HUD"]["SOLID_LANES"], solid)

  def test_set_speed_after_cancel(self):
    cases = (
      # car, mph, engaged, set speed in km/h, shown
      (CAR.HONDA_CIVIC, False, True, 100, 100),
      (CAR.HONDA_CIVIC, False, False, 100, 255),
      (CAR.HONDA_INSIGHT, False, True, 100, 100),
      (CAR.HONDA_INSIGHT, False, False, 100, 100),
      (CAR.HONDA_INSIGHT, False, False, 255, 255),
      (CAR.HONDA_INSIGHT, False, False, 0, 255),
      (CAR.HONDA_CIVIC_2022, True, False, 255, 255),
    )
    for car, mph, enabled, set_speed, shown in cases:
      with self.subTest(car=car, mph=mph, enabled=enabled, set_speed=set_speed):
        CI = CarInterface(CarInterface.get_params(car, gen_empty_fingerprint(), [], True, False, False))
        CI.update([])
        units = CANPacker(DBC[car][Bus.pt]).make_can_msg("CAR_SPEED", CanBus(CI.CP).pt, {"IMPERIAL_UNIT": mph})
        CI.update([(1, [CanData(*units)])])
        CC = structs.CarControl(enabled=enabled, hudControl={"setSpeed": set_speed / 3.6, "speedVisible": enabled})

        parser = CANParser(DBC[car][Bus.pt], [("ACC_HUD", 0)], CanBus(CI.CP).pt)
        parser.update([(1, CI.apply(CC.as_reader(), 0)[1])])
        self.assertEqual(parser.vl["ACC_HUD"]["CRUISE_SPEED"], shown)


class TestHondaCarState(unittest.TestCase):
  def test_bosch_stock_acc_fault(self):
    # (ACC_FAULTED, ACC_PROBLEM, FCM_PROBLEM) -> accFaulted
    cases = [
      ((0, 0, 0), False),
      ((1, 0, 0), False),  # radar starting up
      ((1, 1, 0), True),
      ((1, 0, 1), True),
      ((0, 1, 1), False),
    ]
    for car_model in CAR:
      if not car_model.config.flags & HondaFlags.BOSCH or car_model.config.flags & HondaFlags.BOSCH_RADARLESS:
        continue
      CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], False, False, False)
      packer = CANPacker(DBC[car_model][Bus.pt])
      bus = CanBus(CP).pt
      for (acc_faulted, acc_problem, fcm_problem), expected in cases:
        with self.subTest(car_model=car_model, acc_faulted=acc_faulted, acc_problem=acc_problem, fcm_problem=fcm_problem):
          CI = CarInterface(CP)
          for i in range(3):
            msgs = [
              packer.make_can_msg("ACC_CONTROL", bus, {"ACC_FAULTED": acc_faulted}),
              packer.make_can_msg("ACC_HUD", bus, {"ACC_PROBLEM": acc_problem, "FCM_PROBLEM": fcm_problem}),
            ]
            CS = CI.update([(int(i * 1e8), [CanData(*msg) for msg in msgs])])
          self.assertEqual(CS.accFaulted, expected)

  def test_no_engine_data(self):
    CI = CarInterface(CarInterface.get_params(CAR.ACURA_INTEGRA, gen_empty_fingerprint(), [], False, False, False))
    packer = CANPacker(DBC[CAR.ACURA_INTEGRA][Bus.pt])
    wheel_speeds = {f"WHEEL_SPEED_{s}": 3.6 for s in ("FL", "FR", "RL", "RR")}

    # WHEELS_MOVING drops out for up to 11 messages at a crawl, and two messages can come in one update
    cases = [((0,), True), ((1, 0), False), *[((0,), False)] * 10, ((0,), True)]
    for i, (wheels_moving, standstill) in enumerate(cases):
      with self.subTest(i=i):
        msgs = [packer.make_can_msg("STANDSTILL", 0, {"WHEELS_MOVING": moving}) for moving in wheels_moving]
        msgs.append(packer.make_can_msg("WHEEL_SPEEDS", 0, wheel_speeds))
        CS = CI.update([(int(i * 2e7), [CanData(*msg) for msg in msgs])])
        self.assertEqual(CS.standstill, standstill)
    self.assertAlmostEqual(CS.vEgoRaw, 1.0, places=2)

  def test_set_speed_in_mph(self):
    # what the car sends for each mph it shows
    for car, kph_per_mile in ((CAR.HONDA_CIVIC, 1.6), (CAR.HONDA_CLARITY, 1.6), (CAR.HONDA_CRV, 1.6), (CAR.HONDA_PILOT, 1.609344)):
      CI = CarInterface(CarInterface.get_params(car, gen_empty_fingerprint(), [], True, False, False))
      CI.update([])
      packer = CANPacker(DBC[car][Bus.pt])
      # 64, 69, and 90 mph are a mile off on the first three cars when a mile counts as 1.609 km
      for i, mph in enumerate((25, 64, 69, 90)):
        with self.subTest(car=car, mph=mph):
          sent = round(mph * kph_per_mile)
          msgs = [packer.make_can_msg("CAR_SPEED", 0, {"IMPERIAL_UNIT": 1}), packer.make_can_msg("CRUISE", 0, {"CRUISE_SPEED_PCM": sent})]
          CS = CI.update([(int(i * 1e8), [CanData(*msg) for msg in msgs])])
          self.assertAlmostEqual(CS.cruiseState.speed * 3.6, sent, places=4)
          self.assertEqual(round(CS.cruiseState.speedCluster / 0.44704), mph)

          CC = structs.CarControl(enabled=True, hudControl={"setSpeed": CS.cruiseState.speedCluster, "speedVisible": True}).as_reader()
          can_sends = []
          for _ in range(10):
            can_sends.extend(CI.apply(CC, 0)[1])
          parser = CANParser(DBC[car][Bus.pt], [("ACC_HUD", 0)], 0)
          parser.update([(1, can_sends)])
          self.assertEqual(parser.vl["ACC_HUD"]["CRUISE_SPEED"], sent)

  def test_stock_lane_keeping_on(self):
    cases = (
      # car, openpilot's gas and brakes, warns
      (CAR.HONDA_CIVIC, False, False),
      (CAR.HONDA_CIVIC_2022, False, True),
      (CAR.HONDA_CIVIC_2022, True, False),
      (CAR.HONDA_INSIGHT, False, False),
      (CAR.HONDA_ODYSSEY_RC5, False, True),
    )
    for car, alpha_long, warns in cases:
      with self.subTest(car=car, alpha_long=alpha_long):
        CI = CarInterface(CarInterface.get_params(car, gen_empty_fingerprint(), [], alpha_long, False, False))
        packer = CANPacker(DBC[car][Bus.pt])
        for ready, expected in ((0, False), (1, warns)):
          for i in range(2):
            CS = CI.update([(int(i * 1e8), [CanData(*packer.make_can_msg("LKAS_HUD", CanBus(CI.CP).camera, {"LKAS_READY": ready}))])])
          self.assertEqual(CS.invalidLkasSetting, expected)
