from parameterized import parameterized

from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.chrysler.values import CAR as CHRYSLER
from openpilot.selfdrive.car.gm.radar_interface import RADAR_HEADER_MSG
from openpilot.selfdrive.car.gm.values import CAR as GM, CanBus
from openpilot.selfdrive.car.mazda.values import CAR as MAZDA
from openpilot.selfdrive.car.subaru.values import CAR as SUBARU
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.car.volkswagen.values import CAR as VOLKSWAGEN

from openpilot.frogpilot.selfdrive.car.tests.test_toyota_add_ons import PRE_COLLISION_ADDRESS


class TestDashcam:
  # car, record only on test builds too
  @parameterized.expand([
    (CHRYSLER.RAM_HD_5TH_GEN, False),
    (GM.BUICK_REGAL, False),
    (GM.CHEVROLET_VOLT, False),
    (MAZDA.MAZDA_CX5, False),
    (SUBARU.SUBARU_CROSSTREK_HYBRID, True),
    (SUBARU.SUBARU_FORESTER_PREGLOBAL, False),
    (TOYOTA.TOYOTA_RAV4_PRIME, False),
    (VOLKSWAGEN.VOLKSWAGEN_PASSAT_NMS, False),
  ])
  def test_dashcam_only(self, candidate, always_held):
    fingerprint = gen_empty_fingerprint()

    # Held by name, even with a radar
    if candidate == GM.BUICK_REGAL:
      fingerprint[CanBus.OBSTACLE][RADAR_HEADER_MSG] = 8

    CarInterface, _, _ = interfaces[candidate]

    for release in (False, True):
      Params().put_bool("IsReleaseBranch", release)

      CP = CarInterface.get_params(candidate, fingerprint, [], experimental_long=False, docs=False)

      assert CP.dashcamOnly == (always_held or release), release

  def test_prius_rack(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][PRE_COLLISION_ADDRESS] = 7

    CarInterface, _, _ = interfaces[TOYOTA.TOYOTA_PRIUS]

    for rack, platform in (
      (b"8965B47060\x00\x00\x00\x00\x00\x00", TOYOTA.TOYOTA_PRIUS),
      (b"8965B47070\x00\x00\x00\x00\x00\x00", TOYOTA.TOYOTA_PRIUS_MODIFIED),
    ):
      car_fw = [car.CarParams.CarFw.new_message(ecu="eps", fwVersion=rack)]

      assert CarInterface.get_params(TOYOTA.TOYOTA_PRIUS, fingerprint, car_fw, experimental_long=False, docs=False).carFingerprint == platform, rack
