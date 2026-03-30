import unittest
from unittest.mock import Mock, patch

from opendbc.car import car_helpers, gen_empty_fingerprint, structs
from opendbc.car.chrysler.interface import CarInterface
from opendbc.car.chrysler.values import CAR
from opendbc.car.fw_versions import match_fw_to_car


def get_car_fw(versions):
  return [structs.CarParams.CarFw(address=address, brand="chrysler", fwVersion=fw) for address, fw in versions.items()]


def get_dashcam_only(platform, car_fw, is_release, source=structs.CarParams.FingerprintSource.fw):
  exact_match, matches = match_fw_to_car(car_fw, "", log=False)
  assert matches == {platform}

  match = (platform, gen_empty_fingerprint(), "", car_fw, source, exact_match)
  with patch.object(car_helpers, "fingerprint", return_value=match):
    return car_helpers.get_car(Mock(), Mock(), Mock(), False, is_release).CP.dashcamOnly


class TestGrandCherokee(unittest.TestCase):
  # dash, airbag, brakes, radar, steering, engine, transmission
  ADDRESSES = (0x742, 0x744, 0x747, 0x753, 0x75a, 0x7e0, 0x7e1)
  UNTESTED_CARS = (
    (b"68302217AC", b"68316743AB", b"68306178AD", b"68332015AB", b"68321646AB", b"68315560AC ", b"68314703AI"),
    (b"68331578AC", b"68355364AB", b"68336276AB", b"04672627AB", b"68321646AC", b"68373992AB ", b"68364220AD"),
  )

  def _check_hold(self, versions, held):
    car_fw = get_car_fw(dict(zip(self.ADDRESSES, versions, strict=True)))
    with self.subTest(versions=versions):
      for is_release in (False, True):
        assert get_dashcam_only(CAR.JEEP_GRAND_CHEROKEE, car_fw, is_release) == (held and is_release)

      # picked by hand
      assert not get_dashcam_only(CAR.JEEP_GRAND_CHEROKEE, car_fw, is_release=True, source=structs.CarParams.FingerprintSource.fixed)

  def test_untested_parts(self):
    for untested_car in self.UNTESTED_CARS:
      self._check_hold(untested_car, held=True)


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
