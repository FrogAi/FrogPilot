import random
import unittest

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.structs import CarControl, CarParams
from opendbc.car.fw_versions import build_fw_dict, match_fw_to_car
from opendbc.car.ford.interface import CarInterface
from opendbc.car.ford.values import CAR, DBC, CarControllerParams, FW_QUERY_CONFIG, FW_PATTERN, FordSafetyFlags, get_platform_codes, match_fw_to_car_fuzzy
from opendbc.car.ford.fingerprints import FW_VERSIONS
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.testing import fuzzy_test, parameterized

Ecu = CarParams.Ecu


ECU_ADDRESSES = {
  Ecu.eps: 0x730,          # Power Steering Control Module (PSCM)
  Ecu.abs: 0x760,          # Anti-Lock Brake System (ABS)
  Ecu.fwdRadar: 0x764,     # Cruise Control Module (CCM)
  Ecu.fwdCamera: 0x706,    # Image Processing Module A (IPMA)
  Ecu.engine: 0x7E0,       # Powertrain Control Module (PCM)
  Ecu.shiftByWire: 0x732,  # Gear Shift Module (GSM)
  Ecu.debug: 0x7D0,        # Accessory Protocol Interface Module (APIM)
}


ECU_PART_NUMBER = {
  Ecu.eps: [
    b"14D003",
  ],
  Ecu.abs: [
    b"2D053",
  ],
  Ecu.fwdRadar: [
    b"14D049",
  ],
  Ecu.fwdCamera: [
    b"14F397",  # Ford Q3
    b"14H102",  # Ford Q4
  ],
}


class TestFordFW(unittest.TestCase):
  def test_fw_query_config(self):
    for (ecu, addr, subaddr) in FW_QUERY_CONFIG.extra_ecus:
      assert ecu in ECU_ADDRESSES, "Unknown ECU"
      assert addr == ECU_ADDRESSES[ecu], "ECU address mismatch"
      assert subaddr is None, "Unexpected ECU subaddress"

  @parameterized("car_model, fw_versions", FW_VERSIONS.items())
  def test_fw_versions(self, car_model, fw_versions):
    for (ecu, addr, subaddr), fws in fw_versions.items():
      assert ecu in ECU_PART_NUMBER, "Unexpected ECU"
      assert addr == ECU_ADDRESSES[ecu], "ECU address mismatch"
      assert subaddr is None, "Unexpected ECU subaddress"

      for fw in fws:
        assert len(fw) == 24, "Expected ECU response to be 24 bytes"

        match = FW_PATTERN.match(fw)
        assert match is not None, f"Unable to parse FW: {fw!r}"
        if match:
          part_number = match.group("part_number")
          assert part_number in ECU_PART_NUMBER[ecu], f"Unexpected part number for {fw!r}"

        codes = get_platform_codes([fw])
        assert 1 == len(codes), f"Unable to parse FW: {fw!r}"

  @fuzzy_test(max_examples=100)
  def test_platform_codes_fuzzy_fw(self, fuzzy):
    """Ensure function doesn't raise an exception"""
    get_platform_codes(fuzzy.list(fuzzy.binary))

  def test_platform_codes_spot_check(self):
    # Asserts basic platform code parsing behavior for a few cases
    results = get_platform_codes([
      b"JX6A-14C204-BPL\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      b"NZ6T-14F397-AC\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      b"PJ6T-14H102-ABJ\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      b"LB5A-14C204-EAC\x00\x00\x00\x00\x00\x00\x00\x00\x00",
    ])
    assert results == {(b"X6A", b"J"), (b"Z6T", b"N"), (b"J6T", b"P"), (b"B5A", b"L")}

  def test_fuzzy_match(self):
    for platform, fw_by_addr in FW_VERSIONS.items():
      # Ensure there's no overlaps in platform codes
      for _ in range(20):
        car_fw = []
        for ecu, fw_versions in fw_by_addr.items():
          ecu_name, addr, sub_addr = ecu
          fw = random.choice(fw_versions)
          car_fw.append(CarParams.CarFw(ecu=ecu_name, fwVersion=fw, address=addr,
                                        subAddress=0 if sub_addr is None else sub_addr))

        CP = CarParams(carFw=car_fw)
        matches = match_fw_to_car_fuzzy(build_fw_dict(CP.carFw), CP.carVin, FW_VERSIONS)
        assert matches == {platform}

  def test_match_fw_fuzzy(self):
    offline_fw = {
      (Ecu.eps, 0x730, None): [
        b"L1MC-14D003-AJ\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
        b"L1MC-14D003-AL\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      ],
      (Ecu.abs, 0x760, None): [
        b"L1MC-2D053-BA\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
        b"L1MC-2D053-BD\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      ],
      (Ecu.fwdRadar, 0x764, None): [
        b"LB5T-14D049-AB\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
        b"LB5T-14D049-AD\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      ],
      # We consider all model year hints for ECU, even with different platform codes
      (Ecu.fwdCamera, 0x706, None): [
        b"LB5T-14F397-AD\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
        b"NC5T-14F397-AF\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      ],
    }
    expected_fingerprint = CAR.FORD_EXPLORER_MK6

    # ensure that we fuzzy match on all non-exact FW with changed revisions
    live_fw = {
      (0x730, None): {b"L1MC-14D003-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
      (0x760, None): {b"L1MC-2D053-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
      (0x764, None): {b"LB5T-14D049-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
      (0x706, None): {b"LB5T-14F397-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
    }
    candidates = match_fw_to_car_fuzzy(live_fw, '', {expected_fingerprint: offline_fw})
    assert candidates == {expected_fingerprint}

    # model year hint in between the range should match
    live_fw[(0x706, None)] = {b"MB5T-14F397-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"}
    candidates = match_fw_to_car_fuzzy(live_fw, '', {expected_fingerprint: offline_fw,})
    assert candidates == {expected_fingerprint}

    # unseen model year hint should not match
    live_fw[(0x760, None)] = {b"M1MC-2D053-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"}
    candidates = match_fw_to_car_fuzzy(live_fw, '', {expected_fingerprint: offline_fw})
    assert len(candidates) == 0, "Should not match new model year hint"

  def test_without_eps(self):
    for car in (CAR.FORD_EXPEDITION_MK4, CAR.FORD_F_150_LIGHTNING_MK1):
      with self.subTest(car=car):
        fw = {ecu: CarParams.CarFw(ecu=ecu, fwVersion=versions[0], address=address, brand="ford")
              for (ecu, address, _), versions in FW_VERSIONS[car].items()}
        eps = fw.pop(Ecu.eps)
        assert match_fw_to_car(list(fw.values()), "") == (True, {car})

        # one it doesn't know still counts
        eps.fwVersion = b"NL14-14D003-XX".ljust(24, b"\x00")
        assert match_fw_to_car([*fw.values(), eps], "", allow_fuzzy=False) == (True, set())

  def test_navigator_by_camera(self):
    # what a 2023 Navigator answers. A 2023 Expedition's answers differ by the camera alone
    fw = {ecu: CarParams.CarFw(ecu=ecu, fwVersion=version.ljust(24, b"\x00"), address=ECU_ADDRESSES[ecu], brand="ford")
          for ecu, version in ((Ecu.eps, b"NL14-14D003-AE"), (Ecu.abs, b"PL14-2D053-AB"), (Ecu.fwdRadar, b"ML3T-14D049-AL"), (Ecu.fwdCamera, b""))}
    for camera, platform in ((b"ML3T-14H102-ABT", CAR.FORD_EXPEDITION_MK4), (b"RJ6T-14H102-BAH", CAR.LINCOLN_NAVIGATOR_MK4)):
      with self.subTest(camera=camera):
        fw[Ecu.fwdCamera].fwVersion = camera.ljust(24, b"\x00")
        self.assertEqual(match_fw_to_car(list(fw.values()), ""), (True, {platform}))
        self.assertEqual(match_fw_to_car([fw[ecu] for ecu in fw if ecu != Ecu.eps], ""), (True, {platform}))

        # a version that isn't listed yet
        fw[Ecu.fwdCamera].fwVersion = (camera[:-1] + b"Z").ljust(24, b"\x00")
        self.assertEqual(match_fw_to_car(list(fw.values()), ""), (False, {platform}))

  def test_tron_without_abs(self):
    fw = {ecu: CarParams.CarFw(ecu=ecu, fwVersion=versions[0], address=address, brand="ford")
          for (ecu, address, _), versions in FW_VERSIONS[CAR.FORD_F_150_MK14_5].items()}
    brakes = fw.pop(Ecu.abs)
    assert match_fw_to_car(list(fw.values()), "") == (True, {CAR.FORD_F_150_MK14_5})

    # the brakes' answer is only logged, so another truck's doesn't rule it out
    brakes.fwVersion = b"RL14-2D053-AA".ljust(24, b"\x00")
    brakes.logging = True
    assert match_fw_to_car([*fw.values(), brakes], "") == (True, {CAR.FORD_F_150_MK14_5})

    # without the brakes, a new version is too little to go by
    fw[Ecu.fwdCamera].fwVersion = b"SJ8T-14H102-ABS".ljust(24, b"\x00")
    assert match_fw_to_car(list(fw.values()), "") == (True, set())

  def test_missing_ecu(self):
    # no car is taken for another when a part that some don't answer with is missing
    for platform, fw_by_addr in FW_VERSIONS.items():
      for missing in FW_QUERY_CONFIG.non_essential_ecus:
        fw = [CarParams.CarFw(ecu=ecu, fwVersion=version, address=address, brand="ford")
              for (ecu, address, _), versions in fw_by_addr.items() if ecu != missing for version in versions]
        assert match_fw_to_car(fw, "", allow_fuzzy=False)[1] <= {platform}, (platform, missing)


class TestFordBrakeRequest(unittest.TestCase):
  def sent(self, speed, requests, pitch=0.0):
    """The brake request and gas in each ACC message, for one requested acceleration each"""
    CP = CarInterface.get_params(CAR.FORD_BRONCO_SPORT_MK1, gen_empty_fingerprint(), [], False, False, docs=False)
    CI, packer = CarInterface(CP), CANPacker(DBC[CP.carFingerprint][Bus.pt])
    parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("ACCDATA", 50)], 0)
    CI.update([])
    CI.update([(0, [packer.make_can_msg("BrakeSysFeatures", 0, {"Veh_V_ActlBrk": speed * CV.MS_TO_KPH, "VehVActlBrk_D_Qf": 3})])])

    ret = []
    for accel in requests:
      CC = CarControl(enabled=True, longActive=True, orientationNED=[0.0, pitch, 0.0], actuators={"accel": accel}).as_reader()
      for _ in range(CarControllerParams.ACC_CONTROL_STEP):
        parser.update([(0, CI.apply(CC, 0)[1])])
      ret.append((parser.vl["ACCDATA"]["AccBrkDecel_B_Rq"] == 1, round(parser.vl["ACCDATA"]["AccPrpl_A_Rq"], 2)))
    return ret

  def test_brakes_or_gas(self):
    for speed, pitch, requests, expected in (
      (20.0, 0.0, [-0.4], (False, -0.4)),
      (20.0, 0.0, [-0.55], (False, CarControllerParams.MIN_GAS)),
      (20.0, 0.0, [-0.65], (True, CarControllerParams.INACTIVE_GAS)),
      (20.0, 0.0, [-0.65, -0.4], (True, CarControllerParams.INACTIVE_GAS)),
      # still speeding up, since the request ramps down
      (20.0, 0.0, [1.0, -3.5], (False, CarControllerParams.INACTIVE_GAS)),
      # downhill
      (20.0, -0.06, [-0.1], (True, CarControllerParams.INACTIVE_GAS)),
      # uphill, where the lowest gas would slow the car by less than asked
      (20.0, 0.06, [-1.0], (False, CarControllerParams.INACTIVE_GAS)),
      # pulling away
      (2.5, 0.0, [-0.65, 0.1], (True, 0.1)),
      (4.0, -0.05, [-0.65, 0.6], (True, 0.6)),
      # by less than the hill gives
      (4.0, -0.05, [-0.65, 0.45], (True, CarControllerParams.INACTIVE_GAS)),
    ):
      with self.subTest(speed=speed, pitch=pitch, requests=requests):
        self.assertEqual(self.sent(speed, requests, pitch)[-1], expected)

  def test_hard_stop(self):
    # the brakes are primed with the first message, though the request ramps down
    self.assertEqual(self.sent(20.0, [0.0, -3.5]), [(False, 0.0), (True, CarControllerParams.INACTIVE_GAS)])

  def test_release(self):
    self.assertEqual([braking for braking, _ in self.sent(20.0, [-0.7, -0.4, -0.2])], [True, True, False])


class TestFordDashSpeed(unittest.TestCase):
  def shown(self, platform, kph, dash=None):
    """The dash speed in km/h after two seconds at one speed. Without a dash the car never sends its scale and offset"""
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [], False, False, docs=False)
    CI, packer = CarInterface(CP), CANPacker(DBC[platform][Bus.pt])
    for frame in range(200):
      messages = [packer.make_can_msg("BrakeSysFeatures", 0, {"Veh_V_ActlBrk": kph, "VehVActlBrk_D_Qf": 3})]
      if dash is not None and frame % 10 == 0:
        messages.append(packer.make_can_msg("Cluster_Info_3_FD1", 0, {"DISPLAY_SPEED_SCALING": dash[0], "DISPLAY_SPEED_OFFSET": dash[1]}))
      ret = CI.update([(frame * 10_000_000, messages)])
    return ret.vEgoCluster * 3.6, ret.vEgo * 3.6

  def test_matches_the_dash(self):
    # an F-150 whose own cruise held 55 mph. The shown speed is held steady within half a km/h
    cluster, speed = self.shown(CAR.FORD_F_150_MK14, 87.13, (100.5, 1.0))
    self.assertAlmostEqual(cluster, 88.57, delta=0.51)
    self.assertEqual((round(cluster / 1.609344), round(speed / 1.609344)), (55, 54))

  def test_stopped(self):
    self.assertEqual(self.shown(CAR.FORD_F_150_MK14, 0.0, (100.5, 1.0))[0], 0.0)

  def test_without_the_message(self):
    for platform in (CAR.FORD_F_150_MK14, CAR.FORD_ESCAPE_MK4):
      cluster, speed = self.shown(platform, 87.13)
      self.assertAlmostEqual(cluster, speed, delta=0.51)


class TestFordCarState(unittest.TestCase):
  def test_canfd_metric_set_speed(self):
    CP = CarInterface.get_non_essential_params(CAR.FORD_F_150_MK14)
    CI = CarInterface(CP)
    packer = CANPacker("ford_lincoln_base_pt")

    CI.update([])  # registers the messages to parse
    CS = CI.update([(1, [
      packer.make_can_msg("Cluster_Info1_FD1", 0, {"MetricActv_B_Actl": 1}),
      packer.make_can_msg("EngBrakeData", 0, {"Veh_V_DsplyCcSet": 80}),
    ])])

    self.assertAlmostEqual(CS.cruiseState.speed, 80 * CV.KPH_TO_MS, places=4)

  def test_manual_lamp_fading_at_start(self):
    CP = CarInterface.get_params(CAR.FORD_FOCUS_MK4, gen_empty_fingerprint(), [], False, False, docs=False)
    CI, packer = CarInterface(CP), CANPacker(DBC[CP.carFingerprint][Bus.pt])

    CI.update([])  # registers the messages to parse
    for frame in range(500):
      # a cornering lamp fades for the first second, then its message is back to 1Hz
      lamp_sent = frame % (3 if frame < 100 else 100) == 0
      CS = CI.update([(frame * 10_000_000, [packer.make_can_msg(state.name, cp.bus, {}) for cp in CI.can_parsers.values()
                                            for state in cp.message_states.values() if lamp_sent or state.name != "BCM_Lamp_Stat_FD1"])])
      self.assertTrue(CS.canValid, frame)


class TestFordCurvatureError(unittest.TestCase):
  @parameterized("platform, address, direction", [(CAR.FORD_ESCAPE_MK4, 0x3D3, 1), (CAR.FORD_ESCAPE_MK4, 0x3D3, -1),
                                                  (CAR.FORD_F_150_LIGHTNING_MK1, 0x3D6, 1), (CAR.FORD_F_150_LIGHTNING_MK1, 0x3D6, -1),
                                                  (CAR.FORD_F_150_MK14_5, 0x3D6, 1), (CAR.FORD_F_150_MK14_5, 0x3D6, -1)])
  def test_panda_never_refuses_steering(self, platform, address, direction):
    """Brakes in a curve and runs the controller against the panda's own code, with each turn rate landing just before a new speed"""
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [], False, False, docs=False)
    CI, packer = CarInterface(CP), CANPacker(DBC[platform][Bus.pt])
    safety = libsafety_py.libsafety
    safety.set_safety_hooks(CP.safetyConfigs[-1].safetyModel.raw, CP.safetyConfigs[-1].safetyParam)
    safety.init_tests()

    speed, sent, refused = 24.0, 0, 0
    for frame in range(800):
      safety.set_timer(frame * 10_000)
      messages = [packer.make_can_msg("Yaw_Data_FD1", 0, {"VehYaw_W_Actl": 0.09 * direction, "VehYawWActl_D_Qf": 3})]
      if frame % 2 == 0:
        if frame > 300:
          speed = max(speed - 0.06, 11.0)  # 3 m/s^2
        reading = (speed + (0.03 if frame % 4 else -0.03)) * CV.MS_TO_KPH
        messages += [packer.make_can_msg("BrakeSysFeatures", 0, {"Veh_V_ActlBrk": reading, "VehVActlBrk_D_Qf": 3}),
                     packer.make_can_msg("EngVehicleSpThrottle2", 0, {"Veh_V_ActlEng": reading, "VehVActlEng_D_Qf": 3})]
      for message in messages:
        safety.safety_rx_hook(libsafety_py.make_CANPacket(message[0], 0, message[1]))
      safety.set_controls_allowed(True)
      CI.update([(frame * 10_000_000, messages)])

      # once the car has its speed, ask for more than it's turning
      steering = frame > 100
      CC = CarControl(enabled=True, latActive=steering, actuators={"curvature": -0.02 * direction if steering else 0.0}).as_reader()
      for addr, dat, bus in CI.apply(CC, frame * 10_000_000)[1]:
        if addr == address:
          sent += 1
          refused += not safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus, dat))

    self.assertEqual(sent, 160)
    self.assertEqual(refused, 0, f"{refused} of {sent} refused")


class TestFordTron(unittest.TestCase):
  def params(self, platform, length):
    """The length of the camera's messages, with openpilot longitudinal asked for"""
    fingerprint = gen_empty_fingerprint()
    fingerprint[2] = {0x186: length, 0x3D6: length}
    return CarInterface.get_params(platform, fingerprint, [], True, False, docs=False)

  def test_camera_message_length(self):
    for platform, length, dashcam in ((CAR.FORD_F_150_MK14, 8, False), (CAR.FORD_F_150_MK14, 16, True),
                                      (CAR.FORD_F_150_MK14_5, 8, True), (CAR.FORD_F_150_MK14_5, 16, False)):
      with self.subTest(platform=platform, length=length):
        self.assertEqual(self.params(platform, length).dashcamOnly, dashcam)

  def test_stock_acc(self):
    CP = self.params(CAR.FORD_F_150_MK14_5, 16)
    self.assertFalse(CP.alphaLongitudinalAvailable)
    self.assertFalse(CP.openpilotLongitudinalControl)
    self.assertEqual(CP.safetyConfigs[-1].safetyParam, FordSafetyFlags.CANFD | FordSafetyFlags.TRON)

  def test_sent_messages(self):
    # steering and lane aid alone, with zeros for the signature
    CI = CarInterface(self.params(CAR.FORD_F_150_MK14_5, 16))
    CI.update([])
    sent = {(address, bus, dat[8:]) for _ in range(CarControllerParams.LKAS_UI_STEP) for address, dat, bus in CI.apply(CarControl().as_reader(), 0)[1]}
    self.assertEqual(sent, {(0x3CA, 0, bytes(8)), (0x3D6, 0, bytes(8))})
