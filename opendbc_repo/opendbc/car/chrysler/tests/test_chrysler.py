import unittest
from unittest.mock import Mock, patch

from opendbc.car import car_helpers, gen_empty_fingerprint, structs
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
