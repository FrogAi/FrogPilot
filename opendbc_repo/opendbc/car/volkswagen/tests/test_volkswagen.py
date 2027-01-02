import random
import re
import unittest
from itertools import groupby
from unittest.mock import patch

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, DT_CTRL, gen_empty_fingerprint, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.structs import CarControl, CarParams
from opendbc.car.volkswagen.carcontroller import HCAMitigation
from opendbc.car.volkswagen.interface import CarInterface
from opendbc.car.volkswagen.values import CAR, CarControllerParams as CCP, DBC, VolkswagenSafetyFlags, WMI, match_fw_to_car_fuzzy
from opendbc.car.volkswagen.fingerprints import FW_VERSIONS
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.testing import parameterized

ButtonType = structs.CarState.ButtonEvent.Type
Ecu = CarParams.Ecu

HCA_03 = 0x303

CHASSIS_CODE_PATTERN = re.compile('[A-Z0-9]{2}')
# TODO: determine the unknown groups
SPARE_PART_FW_PATTERN = re.compile(b'\xf1\x87(?P<gateway>[0-9][0-9A-Z]{2})(?P<unknown>[0-9][0-9A-Z][0-9])(?P<unknown2>[0-9A-Z]{2}[0-9])([A-Z0-9]| )')


class TestVolkswagenHCAMitigation(unittest.TestCase):
  STUCK_TORQUE_FRAMES = round(CCP.STEER_TIME_STUCK_TORQUE / (DT_CTRL * CCP.STEER_STEP))

  def test_same_torque_mitigation(self):
    """Same-torque nudge fires at the threshold, in the correct direction, and resets cleanly."""
    hca_mitigation = HCAMitigation(CCP)

    for actuator_value in (-CCP.STEER_MAX, -1, 0, 1, CCP.STEER_MAX):
      hca_mitigation.update(0, 0)  # Reset mitigation state
      for frame in range(self.STUCK_TORQUE_FRAMES + 2):
        should_nudge = actuator_value != 0 and frame == self.STUCK_TORQUE_FRAMES
        expected_torque = actuator_value - (1, -1)[actuator_value < 0] if should_nudge else actuator_value
        assert hca_mitigation.update(actuator_value, actuator_value) == expected_torque, f"{frame=}"


class TestVolkswagenSteeringFault(unittest.TestCase):
  def faults(self, first_message, *statuses):
    """Each status is (name, frames). openpilot sends from the frame `first_message`"""
    CP = CarInterface.get_non_essential_params(CAR.VOLKSWAGEN_GOLF_MK7)
    CI, packer = CarInterface(CP), CANPacker(DBC[CP.carFingerprint][Bus.pt])
    values = {name: value for value, name in CCP(CP).hca_status_values.items()}

    result = []
    for status, frames in statuses:
      for _ in range(frames):
        CS = CI.update([(0, [packer.make_can_msg("LH_EPS_03", 0, {"EPS_HCA_Status": values[status]})])])
        if len(result) >= first_message:
          CI.apply(CarControl().as_reader(), 0)
        result.append((CS.steerFaultTemporary, CS.steerFaultPermanent))
    return result

  def test_slow_start(self):
    # the status reads as DISABLED until the first message arrives
    for first_message in (0, 1000):
      faults = self.faults(first_message, ("DISABLED", 1), ("FAULT", first_message + 300), ("INITIALIZING", 100), ("READY", 100))
      assert faults[1:-100] == [(True, False)] * (first_message + 400)
      assert faults[-100:] == [(False, False)] * 100

  def test_lasting_fault(self):
    assert self.faults(1000, ("DISABLED", 1), ("FAULT", 1700))[-1] == (False, True)
    assert self.faults(0, ("READY", 2000), ("FAULT", 1))[-1] == (False, True)

  def test_mlb_steering_from_the_start(self):
    # 5 and 7 are both steering, and 4 is refusing to
    CI, packer = CarInterface(CarInterface.get_non_essential_params(CAR.AUDI_Q5_MK1)), CANPacker(DBC[CAR.AUDI_Q5_MK1][Bus.pt])
    CI.update([])

    for status, fault in ((5, False), (7, False), (4, True)):
      CS = CI.update([(1, [packer.make_can_msg("LH_EPS_03", 0, {"EPS_HCA_Status": status})])])
      self.assertEqual(CS.steerFaultTemporary, fault, status)


class TestVolkswagenSteerTimeLimit(unittest.TestCase):
  @parameterized("platform, mlb", [(CAR.AUDI_Q5_MK1, True), (CAR.PORSCHE_MACAN_MK1, True), (CAR.VOLKSWAGEN_GOLF_MK7, False)])
  @patch.object(CCP, "STEER_TIME_MITIGATION_START", 2.)
  def test_mitigation(self, platform, mlb):
    """A calm road, a bend that cuts the first moment without steering short, then a calm road again"""
    CI = CarInterface(CarInterface.get_non_essential_params(platform))
    parser = CANParser(DBC[platform][Bus.pt], [("HCA_01", 0)], 0)
    CI.update([])

    steering = []
    for torque, seconds in ((0.1, 3.), (0.5, 1.), (0.1, 8.12)):
      CC = CarControl(latActive=True, actuators={"torque": torque}).as_reader()
      for _ in range(round(seconds / DT_CTRL)):
        if parser.update([(1, CI.apply(CC, 1)[1])]):
          steering.append(parser.vl["HCA_01"]["HCA_01_LM_Offset"] > 0)

    expected = [(True, 606)]
    if mlb:
      # 2 s, 1 s, 5 s after the bend began, 1.1 s for a full reset, 2 s, 1 s
      expected = [(True, 100), (False, 50), (True, 251), (False, 55), (True, 100), (False, 50)]
    self.assertEqual([(steers, len(list(frames))) for steers, frames in groupby(steering)], expected)


class TestVolkswagenInterface(unittest.TestCase):
  def test_alpha_long_unavailable(self):
    # An empty fingerprint is the camera harness
    CP = CarInterface.get_params(CAR.VOLKSWAGEN_GOLF_MK7, gen_empty_fingerprint(), [], alpha_long=True, is_release=False, docs=False)
    assert not CP.openpilotLongitudinalControl


class TestVolkswagenPlatformConfigs(unittest.TestCase):
  def test_spare_part_fw_pattern(self):
    # Relied on for determining if a FW is likely VW
    for platform, ecus in FW_VERSIONS.items():
      with self.subTest(platform=platform.value):
        for fws in ecus.values():
          for fw in fws:
            assert SPARE_PART_FW_PATTERN.match(fw) is not None, f"Bad FW: {fw}"

  def test_chassis_codes(self):
    for platform in CAR:
      with self.subTest(platform=platform.value):
        assert len(platform.config.wmis) > 0, "WMIs not set"
        assert len(platform.config.chassis_codes) > 0, "Chassis codes not set"
        assert all(CHASSIS_CODE_PATTERN.match(cc) for cc in
                   platform.config.chassis_codes), "Bad chassis codes"

        # No two platforms should share chassis codes
        for comp in CAR:
          if platform == comp:
            continue
          assert set() == platform.config.chassis_codes & comp.config.chassis_codes, \
                           f"Shared chassis codes: {comp}"

  def test_custom_fuzzy_fingerprinting(self):
    all_radar_fw = list({fw for ecus in FW_VERSIONS.values() for fw in ecus[Ecu.fwdRadar, 0x757, None]})

    for platform in CAR:
      with self.subTest(platform=platform.name):
        for wmi in WMI:
          for chassis_code in platform.config.chassis_codes | {"00"}:
            vin = ["0"] * 17
            vin[0:3] = wmi
            vin[6:8] = chassis_code
            vin = "".join(vin)

            # Check a few FW cases - expected, unexpected
            for radar_fw in random.sample(all_radar_fw, 5) + [b'\xf1\x875Q0907572G \xf1\x890571', b'\xf1\x877H9907572AA\xf1\x890396']:
              should_match = ((wmi in platform.config.wmis and chassis_code in platform.config.chassis_codes) and
                              radar_fw in all_radar_fw)

              live_fws = {(0x757, None): {radar_fw}}
              matches = match_fw_to_car_fuzzy(live_fws, vin, FW_VERSIONS)

              expected_matches = {platform} if should_match else set()
              assert expected_matches == matches, "Bad match"


class TestVolkswagenButtons(unittest.TestCase):
  @parameterized("platform, message, signal", [(CAR.VOLKSWAGEN_GOLF_MK7, "GRA_ACC_01", "GRA_Verstellung_Zeitluecke"),
                                               (CAR.VOLKSWAGEN_PASSAT_NMS, "GRA_Neu", "GRA_Zeitluecke")])
  def test_distance_button(self, platform, message, signal):
    for value in (1, 2, 3):
      with self.subTest(value=value):
        CI = CarInterface(CarInterface.get_non_essential_params(platform))
        packer = CANPacker(DBC[platform][Bus.pt])

        presses = []
        for sent in (0, value, 0):
          CS = CI.update([(0, [packer.make_can_msg(message, 0, {signal: sent})])])
          presses += [event.pressed for event in CS.buttonEvents if event.type == ButtonType.gapAdjustCruise]
        self.assertEqual(presses, [True, False])

  @parameterized("platform", [(CAR.VOLKSWAGEN_ID4_MK1,), (CAR.VOLKSWAGEN_ID4_MK2,)])
  def test_travel_assist_button(self, platform):
    CI = CarInterface(CarInterface.get_non_essential_params(platform))
    self.assertTrue(CI.CP.safetyConfigs[0].safetyParam & VolkswagenSafetyFlags.MEB_TRAVEL_ASSIST_BUTTON)
    packer = CANPacker(DBC[platform][Bus.pt])
    CI.update([])

    # (SET, Travel Assist), pressed alone and together with SET
    for buttons in (((0, 1), (0, 1), (0, 0)), ((1, 0), (1, 1), (0, 1), (0, 0))):
      presses, enables = [], []
      for set_button, travel_assist in buttons:
        CS = CI.update([(0, [packer.make_can_msg("GRA_ACC_01", 0, {"GRA_Tip_Setzen": set_button, "GRA_TravelAssist": travel_assist})])])
        presses.append([event.pressed for event in CS.buttonEvents if event.type == ButtonType.setCruise])
        enables.append(CS.buttonEnable)

      held = len(buttons) - 2
      self.assertEqual(presses, [[True]] + [[]] * held + [[False]], buttons)
      self.assertEqual(enables, [False] * (held + 1) + [True], buttons)

  def test_travel_assist_button_on_release(self):
    CI = CarInterface(CarInterface.get_params(CAR.VOLKSWAGEN_ID4_MK1, gen_empty_fingerprint(), [], alpha_long=False, is_release=True, docs=False))
    self.assertFalse(CI.CP.safetyConfigs[0].safetyParam & VolkswagenSafetyFlags.MEB_TRAVEL_ASSIST_BUTTON)
    packer = CANPacker(DBC[CAR.VOLKSWAGEN_ID4_MK1][Bus.pt])
    CI.update([])

    for travel_assist in (1, 0):
      CS = CI.update([(0, [packer.make_can_msg("GRA_ACC_01", 0, {"GRA_TravelAssist": travel_assist})])])
      self.assertEqual((list(CS.buttonEvents), CS.buttonEnable), ([], False))


class TestVolkswagenSteeringRelease(unittest.TestCase):
  @parameterized("platform", [(CAR.VOLKSWAGEN_ID4_MK1,), (CAR.CUPRA_BORN_MK1,)])
  def test_panda_never_refuses_steering(self, platform):
    """Lets go of the steering in a curve that openpilot asks more of than the car turns, for good and for a moment, while the panda still allows it"""
    for released in (range(200, 400), range(200, 204)):
      with self.subTest(released=len(released)):
        CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [], False, False, docs=False)
        CI, packer = CarInterface(CP), CANPacker(DBC[platform][Bus.pt])
        safety = libsafety_py.libsafety
        safety.set_safety_hooks(CP.safetyConfigs[-1].safetyModel.raw, CP.safetyConfigs[-1].safetyParam)
        safety.init_tests()

        sent, refused = 0, 0
        for frame in range(400):
          safety.set_timer(frame * 10_000)
          messages = [packer.make_can_msg("ESC_51", 0, {f"{wheel}_Radgeschw": 72.0 for wheel in ("VL", "VR", "HL", "HR")}),
                      packer.make_can_msg("ESP_21", 0, {"ESP_v_Signal": 72.0}),
                      packer.make_can_msg("QFK_01", 0, {"Curvature": 0.002, "Curvature_VZ": 1})]
          for message in messages:
            safety.safety_rx_hook(libsafety_py.make_CANPacket(message[0], 0, message[1]))
          safety.set_controls_allowed(True)
          CI.update([(frame * 10_000_000, messages)])

          CC = CarControl(enabled=True, latActive=frame not in released, currentCurvature=0.002, actuators={"curvature": 0.006}).as_reader()
          for addr, dat, bus in CI.apply(CC, frame * 10_000_000)[1]:
            if addr == HCA_03:
              sent += 1
              refused += not safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus, dat))

        self.assertEqual(sent, 200)
        self.assertEqual(refused, 0, f"{refused} of {sent} refused")


class TestVolkswagenMqbLongitudinal(unittest.TestCase):
  def control(self, v_ego, hold, radar_counters=None, **control):
    """What the car gets while openpilot is on with its own gas and brake"""
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][0xFD] = 8  # gateway harness
    CP = CarInterface.get_params(CAR.VOLKSWAGEN_GOLF_MK7, fingerprint, [], alpha_long=True, is_release=False, docs=False)
    CI, packer = CarInterface(CP), CANPacker(DBC[CP.carFingerprint][Bus.pt])
    parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("ACC_02", 0), ("ACC_06", 0), ("ACC_07", 0)], 0)

    CI.update([])
    CI.update([(1, [packer.make_can_msg("ESP_19", 0, {f"ESP_{wheel}_Radgeschw_02": v_ego * CV.MS_TO_KPH for wheel in ("VL", "VR", "HL", "HR")}),
                    packer.make_can_msg("ESP_21", 0, {"ESP_Haltebestaetigung": hold}),
                    packer.make_can_msg("TSK_06", 0, {"TSK_Status": 3}),
                    *[packer.make_can_msg(message, 2, {"COUNTER": counter}) for message, counter in (radar_counters or {}).items()]])])
    parser.update([(1, CI.apply(CarControl(enabled=True, **control).as_reader(), 1)[1])])
    return parser.vl

  @parameterized("v_ego, hold, hold_request", [(0., True, 4), (0., False, 4), (20., False, 0)])
  def test_gas_override(self, v_ego, hold, hold_request):
    sent = self.control(v_ego, hold, actuators={"longControlState": "stopping"}, cruiseControl={"override": True})

    assert sent["ACC_02"]["ACC_Status_Anzeige"] == 4
    assert sent["ACC_06"]["ACC_StartStopp_Info"]
    assert sent["ACC_06"]["ACC_Status_ACC"] == 4
    assert sent["ACC_07"]["ACC_Anforderung_HMS"] == hold_request
    for message in ("ACC_06", "ACC_07"):
      self.assertAlmostEqual(sent[message]["ACC_Sollbeschleunigung_02"], 3.01)
      assert sent[message]["ACC_Anfahren"] == (hold_request == 4)
      assert not sent[message]["ACC_Anhalten"]

  def test_radar_counters(self):
    radar_counters = {"ACC_02": 3, "ACC_06": 15, "ACC_07": 9}

    sent = self.control(0., False, radar_counters)

    for message, counter in radar_counters.items():
      assert sent[message]["COUNTER"] == (counter + 1) % 16, message


class TestVolkswagenMqbEvo(unittest.TestCase):
  def get_params(self, platform=CAR.VOLKSWAGEN_GOLF_MK8, gateway=True, is_release=False):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][0x24C] = 16  # MEB_Side_Assist_01
    if gateway:
      fingerprint[1][0xFD] = 8
    return CarInterface.get_params(platform, fingerprint, [], alpha_long=True, is_release=is_release, docs=False)

  @parameterized("platform", [(CAR.SKODA_OCTAVIA_MK4,), (CAR.VOLKSWAGEN_GOLF_MK8,)])
  def test_only_records(self, platform):
    for gateway in (True, False):
      for is_release in (True, False):
        CP = self.get_params(platform, gateway, is_release)
        assert CP.dashcamOnly and not CP.alphaLongitudinalAvailable
        self.assertEqual([config.safetyModel for config in CP.safetyConfigs], [CarParams.SafetyModel.noOutput])

  def test_readings(self):
    CI = CarInterface(self.get_params())
    packer = CANPacker(DBC[CI.CP.carFingerprint][Bus.pt])
    CI.update([])

    def update(message, bus, values):
      return CI.update([(1, [packer.make_can_msg(message, bus, values)])])

    for set_speed, expected in ((100.16, 100.16), (327.04, 0.)):  # the last is no set speed
      CS = update("ACC_19", 2, {"ACC_Wunschgeschw_02": set_speed})
      self.assertAlmostEqual(CS.cruiseState.speed * CV.MS_TO_KPH, expected, places=3)

    for message, bus, signal in (("ACC_19", 2, "ACC_Limiter_Mode"), ("Motor_51", 0, "TSK_Limiter_ausgewaehlt")):
      for value in (True, False):
        self.assertEqual(update(message, bus, {signal: value}).cruiseState.nonAdaptive, value)

    for status in range(8):
      CS = update("Motor_51", 0, {"TSK_Status": status})
      self.assertEqual((CS.cruiseState.available, CS.cruiseState.enabled, CS.accFaulted), (2 <= status <= 5, 3 <= status <= 5, status >= 6))

    for side in ("Driver", "Passenger"):
      CS = update("MEB_Side_Assist_01", 0, {f"Blind_Spot_Info_{side}": 1})
      self.assertEqual((CS.leftBlindspot, CS.rightBlindspot), (side == "Driver", side == "Passenger"))


class TestVolkswagenCollisionWarning(unittest.TestCase):
  @parameterized("platform, gateway_message, message, signal", [(CAR.VOLKSWAGEN_GOLF_MK7, 0xFD, "ACC_02", "ACC_Akustik_02"),
                                                                (CAR.VOLKSWAGEN_PASSAT_NMS, 0x1A0, "ACC_GRA_Anzeige", "ACA_Akustik2")])
  def test_chime(self, platform, gateway_message, message, signal):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][gateway_message] = 8
    CP = CarInterface.get_params(platform, fingerprint, [], alpha_long=True, is_release=False, docs=False)

    for alert, chime in (("none", 0), ("steerRequired", 0), ("fcw", 1)):
      with self.subTest(alert=alert):
        CI, parser = CarInterface(CP), CANParser(DBC[platform][Bus.pt], [(message, 0)], 0)
        CI.update([])
        parser.update([(1, CI.apply(CarControl(hudControl={"visualAlert": alert}).as_reader(), 1)[1])])
        self.assertEqual(parser.vl[message][signal], chime)


class TestVolkswagenParkingBrake(unittest.TestCase):
  def test_electric_parking_brake(self):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.VOLKSWAGEN_GOLF_MK7))
    packer = CANPacker(DBC[CI.CP.carFingerprint][Bus.pt])
    CI.update([])

    for light in (0, 1):
      for status, closed in enumerate((False, True, False, False)):  # open, closed, moving, fault
        CS = CI.update([(1, [packer.make_can_msg("Kombi_01", 0, {"KBI_Handbremse": light}), packer.make_can_msg("EPB_01", 0, {"EPB_Status": status})])])
        self.assertEqual(CS.parkingBrake, bool(light) or closed, (light, status))

    # a car with a hand lever never sends it, and CAN has to stay valid there
    self.assertTrue(CI.can_parsers[Bus.pt].message_states[0x104].ignore_alive)
