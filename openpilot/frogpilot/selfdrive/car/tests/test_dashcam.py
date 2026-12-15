from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.car_helpers import interfaces
from opendbc.car.chrysler.values import CAR as CHRYSLER
from opendbc.car.mazda.values import CAR as MAZDA
from opendbc.car.subaru.values import CAR as SUBARU
from opendbc.car.toyota.values import CAR as TOYOTA
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.tests.test_toyota_add_ons import PRE_COLLISION_ADDRESS


class TestDashcam(OpenpilotTestCase):
  def test_dashcam_only(self):
    for candidate, is_release, dashcam_only in (
      (CHRYSLER.JEEP_CHEROKEE_5TH_GEN, False, True),
      (MAZDA.MAZDA_CX5_2022, True, False),
      (SUBARU.SUBARU_CROSSTREK_HYBRID, False, True),
    ):
      assert interfaces[candidate].get_params(candidate, gen_empty_fingerprint(), [], False, is_release, False).dashcamOnly == dashcam_only, candidate

  def test_prius_rack(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][PRE_COLLISION_ADDRESS] = 7

    for rack, platform in (
      (b"8965B47060\x00\x00\x00\x00\x00\x00", TOYOTA.TOYOTA_PRIUS),
      (b"8965B47070\x00\x00\x00\x00\x00\x00", TOYOTA.TOYOTA_PRIUS_MODIFIED),
    ):
      car_fw = [structs.CarParams.CarFw(ecu="eps", fwVersion=rack)]
      CP = interfaces[TOYOTA.TOYOTA_PRIUS].get_params(TOYOTA.TOYOTA_PRIUS, fingerprint, car_fw, False, True, False)

      assert CP.carFingerprint == platform, rack
      assert not CP.dashcamOnly, rack
