import re
import unittest
from unittest.mock import patch

from opendbc.can import CANPacker
from opendbc.car import Bus, car_helpers, gen_empty_fingerprint
from opendbc.car.can_definitions import CanData
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.fw_versions import match_fw_to_car
from opendbc.car.rivian.values import CAR as RIVIAN
from opendbc.car.structs import CarControl, CarParams, CarState
from opendbc.car.tesla.interface import CarInterface
from opendbc.car.tesla.fingerprints import FW_VERSIONS
from opendbc.car.tesla.radar_interface import BOSCH_RADAR_CAN_ADDR, RADAR_START_ADDR, RadarInterface
from opendbc.car.tesla.teslacan import tesla_hw1_checksum
from opendbc.car.tesla.values import CANBUS, CAR, DBC, TeslaSafetyFlags, match_fw_to_car_fuzzy
from opendbc.car.vin import VIN_UNKNOWN
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.testing import parameterized

ButtonType = CarState.ButtonEvent.Type
Ecu = CarParams.Ecu

# Fields prefixed unknown_* we observe structurally but don't know the meaning of.
# Only `platform` has evidence-backed semantic meaning (matches car_model in FW_VERSIONS).
#
# unknown_prefix is everything before the comma; we don't split it because we don't know what its
# parts mean, but observed shape is: <family>_<package>_<triplet> (<build>), e.g.
#   TeMYG4 _ Main     _ 0.0.0 (78)     or     TeM3 _ SP_XP002p2 _ 0.0.0 (23)
#   family   package    triplet build           family  package    triplet build
#
# After the comma, the version string decomposes into:
#   platform             : E/Y/X = car model (Model 3 / Y / X). The only field with known meaning.
#   variant_code         : differentiator WITHIN a platform — hardware/trim/calibration bits packed
#                          into <digit?><letters?><3-digit series>, e.g. '4HP015', '4003', 'L014',
#                          'PR003'. We don't fully know what the parts mean individually, but the
#                          whole string identifies a specific variant within the car model.
#   software_major/minor : numeric components after the first '.' — conventional release numbers.
#                          minor is optional (e.g. 'E4S014.27' has no minor).
#
# Suspected (not confirmed): for M3/MY, `TeM3_*` outer + no-leading-digit variant_code == HW3, and
# `TeMYG4_*` outer + leading-'4' variant_code == HW4 (the 'G4' in TeMYG4 likely denotes Gen 4).
#
# Example full parse of 'TeMYG4_Main_0.0.0 (78),E4HP015.05.0':
#   unknown_prefix='TeMYG4_Main_0.0.0 (78)'
#   platform=E  variant_code=4HP015  software_major=05  software_minor=0
FW_RE = re.compile(
  rb'^(?P<unknown_prefix>.+),' +
  rb'(?P<platform>[EYX])' +
  rb'(?P<variant_code>\d?[A-Z]*\d{3})' +
  rb'\.(?P<software_major>\d+)' +
  rb'(?:\.(?P<software_minor>\d+))?$'
)

# HW1 answers with its part number
HW1_FW_RE = re.compile(rb'^\d{7}-\d{2}-[0-9A-Z]{3}\x00{10}$')

PLATFORM_TO_CAR = {
  b'E': CAR.TESLA_MODEL_3,
  b'Y': CAR.TESLA_MODEL_Y,
  b'X': CAR.TESLA_MODEL_X,
}


class TestTeslaFingerprint(unittest.TestCase):
  def test_fw_platform_code(self):
    # Every EPS FW must parse and its platform letter must match the car it's filed under.
    for car_model, ecus in FW_VERSIONS.items():
      for fw in ecus.get((Ecu.eps, 0x730, None), []):
        if car_model == CAR.TESLA_MODEL_S_HW1:
          assert HW1_FW_RE.match(fw) is not None, f"Unparsable FW: {fw}"
          continue

        m = FW_RE.match(fw)

        assert m is not None, f"Unparsable FW: {fw}"
        assert PLATFORM_TO_CAR[m['platform']] == car_model, f"Platform letter {m['platform']!r} != {car_model.value}: {fw}"

  @parameterized("fw, expected", [
    (b"TeMYG4_Main_0.0.0 (92),E4H015.99.9", {CAR.TESLA_MODEL_3}),
    (b"TeM3_SP_XP002p2_0.0.0 (36),XPR003.99.0", {CAR.TESLA_MODEL_X}),
    (b"TeMYG4_Main_0.0.0 (92),Y4003.99.9", {CAR.TESLA_MODEL_Y}),
    (b"TeMYG4_Main_0.0.0 (999),Y4003.10.2", set()),  # a new build
    (b"TeMYG4_Main_0.0.0 (92),S4003.10.2", set()),  # another model
    (b"TeMYG4_Main_0.0.0 (92),Y4003", set()),  # not in the format
    (b"1016704-00-ZZZ" + bytes(10), set()),  # HW1
  ])
  def test_unlisted_fw(self, fw, expected):
    _, matches = match_fw_to_car([CarParams.CarFw(ecu=Ecu.eps, address=0x730, brand="tesla", fwVersion=fw)], VIN_UNKNOWN)
    assert matches == expected

  def test_each_fw_unlisted(self):
    # with any one version taken out of the list, the rest name its car or none
    for car_model, ecus in FW_VERSIONS.items():
      for fw in ecus[(Ecu.eps, 0x730, None)]:
        others = {}
        for other_car, other_ecus in FW_VERSIONS.items():
          others[other_car] = {ecu: [version for version in versions if version != fw] for ecu, versions in other_ecus.items()}

        assert match_fw_to_car_fuzzy({(0x730, None): {fw}}, VIN_UNKNOWN, others) <= {car_model}, fw

  def test_radar_detection(self):
    # Test radar availability detection for cars with radar DBC defined
    for radar in (True, False):
      fingerprint = gen_empty_fingerprint()
      if radar:
        fingerprint[1][RADAR_START_ADDR] = 8
      CP = CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False, False)
      assert CP.radarUnavailable != radar

  def test_no_radar_car(self):
    # Model X doesn't have radar DBC defined, should always be unavailable
    for radar in (True, False):
      fingerprint = gen_empty_fingerprint()
      if radar:
        fingerprint[1][RADAR_START_ADDR] = 8
      CP = CarInterface.get_params(CAR.TESLA_MODEL_X, fingerprint, [], False, False, False)
      assert CP.radarUnavailable  # Always unavailable since no radar DBC


class TestTeslaUpdate(unittest.TestCase):
  LISTED_FW = b"TeMYG4_Main_0.0.0 (92),Y4003.10.2"
  UPDATED_FW = b"TeMYG4_Main_0.0.0 (92),Y4003.99.9"

  def get_car(self, fw=UPDATED_FW, brand="tesla", vin="1" * 17, is_release=True, cached=False, steering_3_bit=True):
    """cached is a start that uses the versions saved by the last one"""
    fingerprint = gen_empty_fingerprint()
    if steering_3_bit:
      fingerprint[CANBUS.autopilot_party][0x489] = 8

    car_fw = [CarParams.CarFw(ecu=Ecu.eps, address=0x730, brand=brand, fwVersion=fw)]
    cached_params = None
    if cached:
      cached_params = CarParams(brand=brand, carFw=car_fw, carVin=vin).as_reader()
      car_fw = []

    with patch.multiple(car_helpers, can_fingerprint=lambda *a: (None, fingerprint), get_fw_versions_ordered=lambda *a: car_fw,
                        get_present_ecus=lambda *a: set(), get_vin=lambda *a: (-1, -1, vin)):
      return car_helpers.get_car(lambda wait_for_one=False: [], lambda _: None, lambda _: None, False, is_release, cached_params).CP

  @parameterized("car, brand, vin, fw, fuzzy, held", [
    (CAR.TESLA_MODEL_Y, "tesla", "1" * 17, LISTED_FW, False, False),
    (CAR.TESLA_MODEL_Y, "tesla", "1" * 17, UPDATED_FW, True, True),
    (RIVIAN.RIVIAN_R1, "rivian", "7FCT00000N0000000", b"", True, False),  # another brand, matched by the VIN's format
  ])
  def test_release(self, car, brand, vin, fw, fuzzy, held):
    for cached in (False, True):
      for is_release in (False, True):
        CP = self.get_car(fw, brand, vin, is_release, cached)
        assert CP.carFingerprint == car
        assert CP.fuzzyFingerprint == fuzzy
        assert CP.dashcamOnly == (held and is_release), (cached, is_release)

  def test_picked_by_hand(self):
    with patch.dict("os.environ", {"FINGERPRINT": CAR.TESLA_MODEL_Y}):
      assert not self.get_car().dashcamOnly

  def test_old_steering_control(self):
    # a listed build can be on a car that still has the 2-bit DAS_steeringControlType
    CP = self.get_car(is_release=False, steering_3_bit=False)
    assert CP.carFingerprint == CAR.TESLA_MODEL_Y
    assert CP.dashcamOnly


class TestTeslaHW1(unittest.TestCase):
  def params(self, fingerprint=None, alpha_long=False):
    return CarInterface.get_params(CAR.TESLA_MODEL_S_HW1, fingerprint or gen_empty_fingerprint(), [], alpha_long, False, docs=False)

  def update(self, *frames, fingerprint=None):
    """Each frame is {message: {signal: value}}. Returns the car state after the last one"""
    CI, packer = CarInterface(self.params(fingerprint)), CANPacker(DBC[CAR.TESLA_MODEL_S_HW1][Bus.party])
    CI.update([])  # registers the messages to parse

    for frame, messages in enumerate(frames):
      CS = CI.update([(frame * 10_000_000, [packer.make_can_msg(name, CANBUS.autopilot_party if name == "DAS_control" else CANBUS.party, values)
                                            for name, values in messages.items()])])
    return CS

  def test_params(self):
    for alpha_long in (False, True):
      CP = self.params(alpha_long=alpha_long)
      assert CP.openpilotLongitudinalControl == alpha_long
      assert CP.safetyConfigs[0].safetyParam == TeslaSafetyFlags.HW1 | (TeslaSafetyFlags.LONG_CONTROL if alpha_long else 0)

  def test_no_camera(self):
    # a car without Autopilot can have the same EPS firmware, and only records
    assert self.params().dashcamOnly

  def test_autopark(self):
    # openpilot can't turn on while the camera parks the car, and can once cruise is turned on afterwards
    def frame(acc_state, cruise_state):
      return {"DAS_control": {"DAS_accState": acc_state}, "DI_state": {"DI_cruiseState": cruise_state}}

    for acc_state in range(16):
      assert self.update(frame(acc_state, 1), frame(acc_state, 2)).cruiseState.enabled == (acc_state not in range(5, 12)), acc_state

    for acc_state in range(5, 12):
      parked = (frame(11, 1), frame(11, 2), frame(acc_state, 2))
      assert not self.update(*parked).cruiseState.enabled, acc_state
      assert self.update(*parked, frame(0, 1), frame(0, 2)).cruiseState.enabled, acc_state

  def test_doors(self):
    doors = ("BOOT_STATE", "DOOR_STATE_FL", "DOOR_STATE_FR", "DOOR_STATE_FrontTrunk", "DOOR_STATE_RL", "DOOR_STATE_RR")
    assert not self.update({"GTW_carState": dict.fromkeys(doors, 0)}).doorOpen
    for door in doors:
      assert self.update({"GTW_carState": {door: 1}}).doorOpen, door

  def test_invalid_lkas_setting(self):
    for autosteer in (0, 1):
      assert self.update({"MCU_chassisControl": {"MCU_latControlEnable": autosteer}}).invalidLkasSetting == bool(autosteer)

  def test_reverse(self):
    CS = self.update({"DI_torque2": {"DI_vehicleSpeed": -5.0, "DI_gear": 2}})
    self.assertAlmostEqual(CS.vEgoRaw, 5.0 * CV.MPH_TO_MS, places=3)
    assert CS.gearShifter == CarState.GearShifter.reverse
    assert not CS.standstill

  def test_seatbelt(self):
    sdm1 = gen_empty_fingerprint()
    sdm1[CANBUS.party][0x201] = 5
    for buckled in (0, 1):
      assert self.update({"RCM_status": {"RCM_buckleDriverStatus": buckled}}).seatbeltUnlatched == (not buckled)
      assert self.update({"SDM1": {"SDM_bcklDrivStatus": buckled}}, fingerprint=sdm1).seatbeltUnlatched == (not buckled)

  def test_esp_b_checksum(self):
    # as seen on a stopped car, whose ESP_vehicleSpeedQF is 3
    for counter in range(16):
      dat = bytearray(8)
      dat[7] = (counter << 3) | 3
      assert tesla_hw1_checksum(0x155, None, dat) == (0xF3 - 0x10 * counter) & 0xFF

  def test_radar(self):
    assert self.params().radarUnavailable

    fingerprint = gen_empty_fingerprint()
    fingerprint[1][BOSCH_RADAR_CAN_ADDR] = 8
    CP = self.params(fingerprint)
    assert not CP.radarUnavailable
    RI, packer = RadarInterface(CP), CANPacker(DBC[CAR.TESLA_MODEL_S_HW1][Bus.radar])

    def update(frame, points, hw_fail=0):
      """points is {index: (dRel, yRel, vRel, the B message's cycle)}, the A messages are all from cycle 0"""
      messages = [packer.make_can_msg("TeslaRadarSguInfo", 1, {"RADC_HWFail": hw_fail})]
      for i in range(32):
        d_rel, y_rel, v_rel, cycle = points.get(i, (0, 0, 0, 0))
        messages.append(packer.make_can_msg(f"RadarPoint{i}_A", 1, {"Tracked": i in points, "LongDist": d_rel, "LatDist": y_rel, "LongSpeed": v_rel}))
        messages.append(packer.make_can_msg(f"RadarPoint{i}_B", 1, {"Index2": cycle}))
      return RI.update([(frame * 100_000_000, messages)])

    rd = update(0, {3: (40.0, 1.5, -2.0, 0), 31: (80.0, -3.0, 1.0, 1)})
    assert not rd.errors.radarFault
    assert [(p.dRel, p.yRel, p.vRel) for p in rd.points] == [(40.0, 1.5, -2.0)]  # 31's messages are from two cycles
    track_id = rd.points[0].trackId

    rd = update(1, {3: (39.0, 1.5, -2.0, 0), 31: (80.0, -3.0, 1.0, 0)})
    assert [p.dRel for p in rd.points] == [39.0, 80.0]
    assert rd.points[0].trackId == track_id

    rd = update(2, {}, hw_fail=1)
    assert not rd.points
    assert rd.errors.radarFault


class TestTeslaCancel(unittest.TestCase):
  def cancels(self, *steps, alpha_long=True):
    """Each step is (frames, cruise on, scroll wheel pressed, stock cruise state). Returns the frames a cancel was pressed on."""
    CP = CarInterface.get_params(CAR.TESLA_MODEL_Y, gen_empty_fingerprint(), [], alpha_long, False, docs=False)
    CP.openpilotLongitudinalControl = alpha_long
    CI, packer = CarInterface(CP), CANPacker(DBC[CAR.TESLA_MODEL_Y][Bus.party])
    pressed, frame = [], 0
    for frames, cruise, scroll, state in steps:
      for _ in range(frames):
        messages = [packer.make_can_msg("DI_state", 0, {"DI_cruiseState": 2 if cruise else 1}),
                    packer.make_can_msg("UI_warning", 0, {"scrollWheelPressed": scroll}),
                    packer.make_can_msg("DAS_control", 2, {"DAS_accState": state})]
        CS = CI.update([(frame * 10_000_000, messages)])
        pressed += [frame for event in CS.buttonEvents if event.type == ButtonType.cancel and event.pressed]
        frame += 1
    return pressed

  def test_press(self):
    assert self.cancels((100, False, 0, 4), (200, True, 0, 4), (10, True, 1, 4), (5, True, 0, 4), (50, True, 0, 13)) == [315]

  def test_not_a_press(self):
    assert not self.cancels((100, True, 0, 4), (50, True, 0, 13)), "no scroll wheel"
    assert not self.cancels((100, True, 0, 4), (10, True, 1, 4), (100, True, 0, 4), (50, True, 0, 13)), "scroll wheel over a second ago"
    assert not self.cancels((100, True, 0, 4), (10, True, 1, 4), (100, True, 0, 4)), "scroll wheel alone"
    assert not self.cancels((100, False, 0, 13), (10, True, 1, 13), (200, True, 0, 13)), "held since before it was on"
    assert not self.cancels((100, False, 0, 4), (10, True, 1, 4), (30, True, 0, 13), (10, True, 0, 4)), "while turning on"

  def test_stock_cruise(self):
    assert not self.cancels((200, True, 0, 4), (10, True, 1, 4), (50, True, 0, 13), alpha_long=False)


class TestTeslaShownSpeed(unittest.TestCase):
  @parameterized("car, frames, shown", [
    (CAR.TESLA_MODEL_Y, ("d1d06b3d00000000",), 61 * CV.MPH_TO_MS),
    (CAR.TESLA_MODEL_Y, ("f9d06b6302000000",), 99 * CV.KPH_TO_MS),
    (CAR.TESLA_MODEL_Y, ("f9d06b6302000000", "96d16bff02000000"), 98 * CV.KPH_TO_MS),  # shows 99 km/h, then nothing
    (CAR.TESLA_MODEL_X, ("f9d06b6302000000",), 98 * CV.KPH_TO_MS),
  ])
  def test_shown_speed(self, car, frames, shown):
    """The car measures 98 km/h in every frame. They're raw, since a packed one matches the DBC even where the DBC is wrong"""
    CP = CarInterface.get_params(car, gen_empty_fingerprint(), [], False, False, docs=False)
    CI = CarInterface(CP)
    CI.update([])  # registers the messages to parse

    for frame, dat in enumerate(frames):
      CS = CI.update([(frame * 10_000_000, [CanData(0x257, bytes.fromhex(dat), 0)])])

    self.assertAlmostEqual(CS.vEgoCluster, shown, places=3)


class TestTeslaSteeringStart(unittest.TestCase):
  @parameterized("car, direction, hands_on_level", [
    (car, direction, hands_on_level) for car in (CAR.TESLA_MODEL_S_HW1, CAR.TESLA_MODEL_Y) for direction in (1, -1) for hands_on_level in (0, 3)
  ])
  def test_panda_never_refuses_steering(self, car, direction, hands_on_level):
    """Turns on with the wheel held past the lateral accel limit, then brings it back, and runs the controller against the panda's own code"""
    CP = CarInterface.get_params(car, gen_empty_fingerprint(), [], False, False, docs=False)
    CI, packer = CarInterface(CP), CANPacker(DBC[car][Bus.party])
    safety = libsafety_py.libsafety
    safety.set_safety_hooks(CP.safetyConfigs[-1].safetyModel.raw, CP.safetyConfigs[-1].safetyParam)
    safety.init_tests()

    sent, refused, steering = 0, 0, 0
    for frame in range(400):
      engaged, held = frame >= 100, frame < 200
      # the limits are 28.7 and 28.8 at this speed
      angle = direction * max(35.0 - 0.3 * max(frame - 200, 0), 10.0)

      safety.set_timer(frame * 10_000)
      messages = [packer.make_can_msg("DI_state", 0, {"DI_cruiseState": 2 if engaged else 1})]
      if car == CAR.TESLA_MODEL_S_HW1:
        messages += [packer.make_can_msg("DI_torque2", 0, {"DI_vehicleSpeed": 17.0 * CV.MS_TO_MPH}),
                     packer.make_can_msg("EPAS_sysStatus", 0, {"EPAS_internalSAS": -angle, "EPAS_handsOnLevel": hands_on_level if held else 0})]
      else:
        messages += [packer.make_can_msg("DI_speed", 0, {"DI_vehicleSpeed": 17.0 * CV.MS_TO_KPH}),
                     packer.make_can_msg("EPAS3S_sysStatus", 0, {"EPAS3S_internalSAS": -angle, "EPAS3S_handsOnLevel": hands_on_level if held else 0})]
      for message in messages:
        safety.safety_rx_hook(libsafety_py.make_CANPacket(message[0], 0, message[1]))
      CI.update([(frame * 10_000_000, messages)])

      CC = CarControl(enabled=engaged, latActive=engaged, actuators={"steeringAngleDeg": 10.0 * direction}).as_reader()
      for addr, dat, bus in CI.apply(CC, frame * 10_000_000)[1]:
        refused += not safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus, dat))
        if addr == 0x488:
          sent += 1
          steering += dat[2] >> 5 != 0  # DAS_steeringControlType

    self.assertEqual(sent, 200)
    self.assertEqual(refused, 0)
    self.assertGreater(steering, 80, "started too late")
