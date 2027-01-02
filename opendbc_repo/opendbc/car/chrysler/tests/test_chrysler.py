import itertools
import unittest
from unittest.mock import Mock, patch

from opendbc.car import car_helpers, gen_empty_fingerprint, structs
from opendbc.car.chrysler.fingerprints import FW_VERSIONS
from opendbc.car.chrysler.interface import CarInterface
from opendbc.car.chrysler.values import CAR, PLATFORM_CODE_ECUS, SHARED_PARTS, match_fw_to_car_fuzzy
from opendbc.car.fw_versions import match_fw_to_car


def get_car_fw(versions):
  return [structs.CarParams.CarFw(address=address, brand="chrysler", fwVersion=fw) for address, fw in versions.items()]


def get_dashcam_only(platform, car_fw, is_release, source=structs.CarParams.FingerprintSource.fw):
  exact_match, matches = match_fw_to_car(car_fw, "", log=False)
  assert matches == {platform}

  match = (platform, gen_empty_fingerprint(), "", car_fw, source, exact_match)
  with patch.object(car_helpers, "fingerprint", return_value=match):
    return car_helpers.get_car(Mock(), Mock(), Mock(), False, is_release).CP.dashcamOnly


class TestChryslerFingerprint(unittest.TestCase):
  @staticmethod
  def _closest_versions(platform, other):
    # the platform's versions, with the other platform's part numbers wherever it has them too
    closest = {}
    for ecu, versions in FW_VERSIONS[platform].items():
      part_numbers = {fw[:8] for fw in FW_VERSIONS[other].get(ecu, [])}
      closest[ecu[1:]] = {([fw for fw in versions if fw[:8] in part_numbers] or versions)[0]}
    return closest

  def test_new_revisions(self):
    for platform, fws in FW_VERSIONS.items():
      with self.subTest(platform=platform):
        car_fw = [structs.CarParams.CarFw(ecu=ecu, fwVersion=versions[0][:8] + b"ZZ" + versions[0][10:], brand="chrysler", address=addr)
                  for (ecu, addr, _), versions in fws.items()]
        assert match_fw_to_car(car_fw, "", log=False) == (False, {platform})

  def test_new_part_numbers(self):
    for platform, fws in FW_VERSIONS.items():
      addrs = [ecu[1:] for ecu in fws if ecu[0] in PLATFORM_CODE_ECUS]
      for other in FW_VERSIONS.keys() - {platform}:
        live_fw = self._closest_versions(platform, other)
        assert match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS) == {platform}

        for addr in addrs:
          with self.subTest(platform=platform, other=other, addr=hex(addr[0])):
            # the hybrids don't list their brakes and the SRT its airbag, so they have none to spare
            one_new = live_fw | {addr: {b"99999999AA"}}
            assert match_fw_to_car_fuzzy(one_new, "", FW_VERSIONS) == ({platform} if len(addrs) == 4 else set())

            assert match_fw_to_car_fuzzy(live_fw | {addr: set()}, "", FW_VERSIONS) == set()

            for second_addr in set(addrs) - {addr}:
              assert match_fw_to_car_fuzzy(one_new | {second_addr: {b"99999999AA"}}, "", FW_VERSIONS) == set()

  def test_new_part_number_on_release(self):
    # with a part number nobody has listed, a car can be one that isn't listed, so it needs a drive first
    Ecu = structs.CarParams.Ecu
    updated = {ecu: versions[0][:8] + b"ZZ" + versions[0][10:] for ecu, versions in FW_VERSIONS[CAR.DODGE_DURANGO].items()}
    new_part = updated | {(Ecu.eps, 0x75a, None): b"99999999AA"}
    # two listed versions were always enough
    known = new_part | {(Ecu.combinationMeter, 0x742, None): b"68454261AD", (Ecu.engine, 0x7e0, None): b"05035786AE "}
    hybrid = {ecu: versions[0][:8] + b"ZZ" + versions[0][10:] for ecu, versions in FW_VERSIONS[CAR.CHRYSLER_PACIFICA_2019_HYBRID].items()}
    # its brakes answer here, and aren't in its list
    hybrid[(Ecu.abs, 0x7e4, None)] = b"99999999AA"

    for platform, versions, held in ((CAR.DODGE_DURANGO, updated, False), (CAR.DODGE_DURANGO, new_part, True), (CAR.DODGE_DURANGO, known, False),
                                     (CAR.CHRYSLER_PACIFICA_2019_HYBRID, hybrid, False)):
      car_fw = [structs.CarParams.CarFw(ecu=ecu, fwVersion=fw, brand="chrysler", address=addr, logging=addr == 0x7e4)
                for (ecu, addr, _), fw in versions.items()]
      for is_release in (False, True):
        with self.subTest(platform=platform, held=held, is_release=is_release):
          assert get_dashcam_only(platform, car_fw, is_release) == (held and is_release)

  def test_part_number_of_another_platform(self):
    for platform, fws in FW_VERSIONS.items():
      for other in FW_VERSIONS.keys() - {platform}:
        live_fw = self._closest_versions(platform, other)
        for ecu, versions in fws.items():
          part_numbers = {fw[:8] for fw in versions} | SHARED_PARTS.get(platform, set())
          other_versions = [fw for fw in FW_VERSIONS[other].get(ecu, []) if fw[:8] not in part_numbers]
          if ecu[0] not in PLATFORM_CODE_ECUS or not other_versions:
            continue

          with self.subTest(platform=platform, other=other, ecu=ecu):
            # FrogPilot variables
            swapped_fw = live_fw | {ecu[1:]: {other_versions[0]}}

            # with this part, it's the other platform if that one lists the rest too
            other_parts = {(other_ecu[1:], fw[:8]) for other_ecu, other_fws in FW_VERSIONS[other].items() for fw in other_fws}

            is_other = all((fw_ecu[1:], fw[:8]) in other_parts for fw_ecu in fws if fw_ecu[0] in PLATFORM_CODE_ECUS for fw in swapped_fw[fw_ecu[1:]])
            assert match_fw_to_car_fuzzy(swapped_fw, "", FW_VERSIONS) == ({other} if is_other else set())

  def test_unlisted_platform(self):
    # a platform nobody has added isn't taken for the one closest to it
    for platform in FW_VERSIONS:
      others = {other: fws for other, fws in FW_VERSIONS.items() if other != platform}
      for other in others:
        with self.subTest(platform=platform, other=other):
          assert match_fw_to_car_fuzzy(self._closest_versions(platform, other), "", others) == set()


class TestGrandCherokee(unittest.TestCase):
  # dash, airbag, brakes, radar, steering, engine, transmission
  ADDRESSES = (0x742, 0x744, 0x747, 0x753, 0x75a, 0x7e0, 0x7e1)
  KNOWN_CAR = (b"68302211AC", b"68309533AA", b"68306178AD", b"04672627AB", b"68321644AB", b"68284455AI ", b"68311218AC")
  UNTESTED_CARS = (
    (b"68302217AC", b"68316743AB", b"68306178AD", b"68332015AB", b"68321646AB", b"68315560AC ", b"68314703AI"),
    (b"68331578AC", b"68355364AB", b"68336276AB", b"04672627AB", b"68321646AC", b"68373992AB ", b"68364220AD"),
  )

  @staticmethod
  def _new_revisions(versions):
    return tuple(fw[:8] + b"ZZ" + fw[10:] for fw in versions)

  def _check_hold(self, versions, held):
    car_fw = get_car_fw(dict(zip(self.ADDRESSES, versions, strict=True)))
    with self.subTest(versions=versions):
      for is_release in (False, True):
        assert get_dashcam_only(CAR.JEEP_GRAND_CHEROKEE, car_fw, is_release) == (held and is_release)

      # picked by hand
      assert not get_dashcam_only(CAR.JEEP_GRAND_CHEROKEE, car_fw, is_release=True, source=structs.CarParams.FingerprintSource.fixed)

  def test_shared_airbag(self):
    # the airbag is only on the 2019-21's list, so that it still counts for those, also with a steering computer that isn't listed
    assert not get_dashcam_only(CAR.JEEP_GRAND_CHEROKEE_2019, get_car_fw({0x744: b"68355364AB", 0x75a: b"99999999AA", 0x7e0: b"05035674AB "}), is_release=True)

    # an older one with it wasn't recognized before, since each part was another car's
    self._check_hold((self.KNOWN_CAR[0], b"68355364AB", *self.KNOWN_CAR[2:]), held=True)

  def test_untested_parts(self):
    for untested_car in self.UNTESTED_CARS:
      updated_car = self._new_revisions(untested_car)
      self._check_hold(untested_car, held=True)
      self._check_hold(updated_car, held=True)

      # known only by its engine
      self._check_hold((*untested_car[:2], b"68252642AF", *untested_car[3:5], self.KNOWN_CAR[5], untested_car[6]), held=True)

      # known by its other parts, with an untested engine and transmission
      self._check_hold(self._new_revisions(self.KNOWN_CAR)[:5] + untested_car[5:], held=False)

      # an untested transmission doesn't make up for a steering computer that isn't listed
      self._check_hold((self.KNOWN_CAR[0], *self._new_revisions(self.KNOWN_CAR)[1:4], b"99999999AA", b"99999999AA", untested_car[6]), held=True)

      # any two versions of a known car were enough before the untested parts were listed
      for first, second in itertools.combinations((0, 1, 2, 5, 6), 2):
        versions = list(updated_car)
        versions[first] = self.KNOWN_CAR[first]
        versions[second] = self.KNOWN_CAR[second]
        self._check_hold(versions, held=False)


class TestGrandCherokeeSRT(unittest.TestCase):
  VERSIONS = {
    0x742: b"68243353AG",
    0x744: b"68309533AA",
    0x747: b"68252642AF",
    0x753: b"68251506AF",
    0x75a: b"68252416AL",
    0x7e0: b"68277171AG ",
    0x7e1: b"05035476AE",
  }

  def test_dashcam_only(self):
    for is_release in (False, True):
      with self.subTest(is_release=is_release):
        CP = CarInterface.get_params(CAR.JEEP_GRAND_CHEROKEE_SRT_2016, gen_empty_fingerprint(), [], alpha_long=False, is_release=is_release, docs=False)
        assert CP.dashcamOnly

  def test_shared_versions(self):
    # the airbag is only on the normal car's list and the brakes are on both, so neither costs the normal car its match
    assert match_fw_to_car(get_car_fw(self.VERSIONS), "", log=False) == (True, {CAR.JEEP_GRAND_CHEROKEE_SRT_2016})

    for versions in ({0x744: b"68309533AA", 0x7e0: b"05035920AE "}, {0x742: b"68302211AC", 0x747: b"68252642AF", 0x7e0: b"05035920AE "}):
      with self.subTest(versions=versions):
        assert match_fw_to_car(get_car_fw(versions), "", log=False) == (False, {CAR.JEEP_GRAND_CHEROKEE})

  def test_unlisted(self):
    # by part numbers it isn't taken for the normal car, which has the same airbag and brakes
    others = {platform: fws for platform, fws in FW_VERSIONS.items() if platform != CAR.JEEP_GRAND_CHEROKEE_SRT_2016}
    assert match_fw_to_car_fuzzy({(address, None): {fw} for address, fw in self.VERSIONS.items()}, "", others) == set()
