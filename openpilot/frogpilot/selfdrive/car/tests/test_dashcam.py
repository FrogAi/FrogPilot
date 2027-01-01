from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.car_helpers import interfaces
from opendbc.car.chrysler.values import CAR as CHRYSLER
from opendbc.car.mazda.values import CAR as MAZDA
from opendbc.car.subaru.values import CAR as SUBARU
from opendbc.car.toyota.values import CAR as TOYOTA
from openpilot.common.test import OpenpilotTestCase


class TestDashcam(OpenpilotTestCase):
  def test_dashcam_only(self):
    for candidate, is_release, dashcam_only in (
      (CHRYSLER.JEEP_CHEROKEE_5TH_GEN, False, True),
      (MAZDA.MAZDA_CX5_2022, True, False),
      (SUBARU.SUBARU_CROSSTREK_HYBRID, False, True),
    ):
      assert interfaces[candidate].get_params(candidate, gen_empty_fingerprint(), [], False, is_release, False).dashcamOnly == dashcam_only, candidate

  def test_prius_rack(self):
    car_fw = [structs.CarParams.CarFw(ecu="eps", fwVersion=b"8965B47070\x00\x00\x00\x00\x00\x00")]

    assert not interfaces[TOYOTA.TOYOTA_PRIUS].get_params(TOYOTA.TOYOTA_PRIUS, gen_empty_fingerprint(), car_fw, False, True, False).dashcamOnly
