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
from opendbc.car.tesla.radar_interface import RADAR_START_ADDR
from opendbc.car.tesla.values import CANBUS, CAR, DBC, match_fw_to_car_fuzzy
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
  @parameterized("direction, hands_on_level", [(1, 0), (-1, 0), (1, 3), (-1, 3)])
  def test_panda_never_refuses_steering(self, direction, hands_on_level):
    """Turns on with the wheel held past the lateral accel limit, then brings it back, and runs the controller against the panda's own code"""
    CP = CarInterface.get_params(CAR.TESLA_MODEL_Y, gen_empty_fingerprint(), [], False, False, docs=False)
    CI, packer = CarInterface(CP), CANPacker(DBC[CAR.TESLA_MODEL_Y][Bus.party])
    safety = libsafety_py.libsafety
    safety.set_safety_hooks(CP.safetyConfigs[-1].safetyModel.raw, CP.safetyConfigs[-1].safetyParam)
    safety.init_tests()

    sent, refused, steering = 0, 0, 0
    for frame in range(400):
      engaged, held = frame >= 100, frame < 200
      angle = direction * max(35.0 - 0.3 * max(frame - 200, 0), 10.0)  # the limit is 28.8 at this speed

      safety.set_timer(frame * 10_000)
      messages = [packer.make_can_msg("DI_speed", 0, {"DI_vehicleSpeed": 17.0 * CV.MS_TO_KPH}),
                  packer.make_can_msg("DI_state", 0, {"DI_cruiseState": 2 if engaged else 1}),
                  packer.make_can_msg("EPAS3S_sysStatus", 0, {"EPAS3S_internalSAS": -angle, "EPAS3S_handsOnLevel": hands_on_level if held else 0})]
      for message in messages:
        safety.safety_rx_hook(libsafety_py.make_CANPacket(message[0], 0, message[1]))
      CI.update([(frame * 10_000_000, messages)])

      CC = CarControl(enabled=engaged, latActive=engaged, actuators={"steeringAngleDeg": 10.0 * direction}).as_reader()
      for addr, dat, bus in CI.apply(CC, frame * 10_000_000)[1]:
        if addr == 0x488:
          sent += 1
          refused += not safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus, dat))
          steering += dat[2] >> 5  # DAS_steeringControlType

    self.assertEqual(sent, 200)
    self.assertEqual(refused, 0, f"{refused} of {sent} refused")
    self.assertGreater(steering, 80, "started too late")
