import re
import unittest

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.structs import CarControl, CarParams
from opendbc.car.tesla.interface import CarInterface
from opendbc.car.tesla.fingerprints import FW_VERSIONS
from opendbc.car.tesla.radar_interface import RADAR_START_ADDR
from opendbc.car.tesla.values import CAR, DBC
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.testing import parameterized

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
