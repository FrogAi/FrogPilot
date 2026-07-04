import pytest

from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car import car_helpers, gen_empty_fingerprint
from openpilot.selfdrive.car.chrysler.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.chrysler.interface import CarInterface
from openpilot.selfdrive.car.chrysler.values import CAR, match_fw_to_car_fuzzy
from openpilot.selfdrive.car.fw_versions import match_fw_to_car

Ecu = car.CarParams.Ecu

DASH = (Ecu.combinationMeter, 0x742, None)
AIRBAG = (Ecu.srs, 0x744, None)
BRAKES = (Ecu.abs, 0x747, None)
RADAR = (Ecu.fwdRadar, 0x753, None)
STEERING = (Ecu.eps, 0x75a, None)
ENGINE = (Ecu.engine, 0x7e0, None)
TRANSMISSION = (Ecu.transmission, 0x7e1, None)


def updated(platform, changed):
  """The versions of a car whose updates changed every revision, with those in changed in place of its own"""
  versions = {ecu: fws[0][:8] + b"ZZ" + fws[0][10:] for ecu, fws in FW_VERSIONS[platform].items()} | changed
  return [car.CarParams.CarFw(ecu=ecu[0], address=ecu[1], brand="chrysler", fwVersion=fw) for ecu, fw in versions.items() if fw is not None]


def check_release(mocker, platform, changed, held):
  params = Params()
  params.put("CarParamsCache", car.CarParams.new_message(carFw=updated(platform, changed), carVin="1" * 17).to_bytes())

  mocker.patch.object(car_helpers, "can_fingerprint", return_value=(None, gen_empty_fingerprint()))
  mocker.patch.object(car_helpers.messaging, "drain_sock_raw")

  for release in (False, True):
    params.put_bool("IsReleaseBranch", release)

    _, CP = car_helpers.get_car(None, None, False)

    assert CP.carFingerprint == platform, changed
    assert CP.dashcamOnly == (held and release), changed

  # picked by hand
  with pytest.MonkeyPatch.context() as monkeypatch:
    monkeypatch.setenv("FINGERPRINT", platform)
    assert not car_helpers.get_car(None, None, False)[1].dashcamOnly, changed


class TestChryslerFingerprint:
  def test_new_revisions(self):
    for platform in FW_VERSIONS:
      assert match_fw_to_car(updated(platform, {}), "", log=False) == (False, {platform})

  @pytest.mark.parametrize("changed", [
    {BRAKES: b"99999999AA", STEERING: b"99999999AA"},  # two that nobody has listed
    {STEERING: b"68321646AC"},  # another platform's
    {STEERING: None},  # no answer
  ])
  def test_other_part_numbers(self, changed):
    assert match_fw_to_car(updated(CAR.DODGE_DURANGO, changed), "", log=False) == (True, set())

  @pytest.mark.parametrize("platform, changed, held", [
    (CAR.DODGE_DURANGO, {ENGINE: b"99999999AA "}, False),
    (CAR.DODGE_DURANGO, {STEERING: b"99999999AA"}, True),
    # a hybrid's brakes answer here, and aren't in its list
    (CAR.CHRYSLER_PACIFICA_2019_HYBRID, {(Ecu.abs, 0x7e4, None): b"99999999AA"}, False),
  ])
  def test_release(self, mocker, platform, changed, held):
    check_release(mocker, platform, changed, held)


class TestGrandCherokee:
  def test_shared_airbag(self, mocker):
    # it's only on the 2019-21's list, so that it still counts for those
    versions = {0x744: b"68355364AB", 0x7e0: b"05035674AB "}
    car_fw = [car.CarParams.CarFw(address=address, brand="chrysler", fwVersion=fw) for address, fw in versions.items()]

    assert match_fw_to_car(car_fw, "", log=False) == (False, {CAR.JEEP_GRAND_CHEROKEE_2019})

    # also with a steering computer that isn't listed
    check_release(mocker, CAR.JEEP_GRAND_CHEROKEE_2019, {AIRBAG: b"68355364AB", STEERING: b"99999999AA", ENGINE: b"05035674AB "}, False)

    # an older one with it wasn't recognized before
    check_release(mocker, CAR.JEEP_GRAND_CHEROKEE, {DASH: b"68302211AC", AIRBAG: b"68355364AB", ENGINE: b"68284455AI "}, True)

  @pytest.mark.parametrize("untested_car", [
    {DASH: b"68302217AC", AIRBAG: b"68316743AB", BRAKES: b"68306178AD", RADAR: b"68332015AB", STEERING: b"68321646AB", ENGINE: b"68315560AC ",
     TRANSMISSION: b"68314703AI"},
    {DASH: b"68331578AC", AIRBAG: b"68355364AB", BRAKES: b"68336276AB", RADAR: b"04672627AB", STEERING: b"68321646AC", ENGINE: b"68373992AB ",
     TRANSMISSION: b"68364220AD"},
  ])
  def test_untested_parts(self, mocker, untested_car):
    updated_car = {ecu: fw[:8] + b"ZZ" + fw[10:] for ecu, fw in untested_car.items()}

    for changed, held in (
      (untested_car, True),
      (updated_car, True),
      # its dash is its only new part
      ({DASH: untested_car[DASH]}, True),
      # its steering isn't listed, and only its dash is known
      ({DASH: b"68302211AC", STEERING: b"99999999AA", TRANSMISSION: untested_car[TRANSMISSION]}, True),
      # two listed versions were always enough
      (updated_car | {DASH: b"68302211AC", ENGINE: b"68284455AI "}, False),
      # known by its other parts
      ({ENGINE: untested_car[ENGINE], TRANSMISSION: untested_car[TRANSMISSION]}, False),
    ):
      check_release(mocker, CAR.JEEP_GRAND_CHEROKEE, changed, held)


class TestGrandCherokeeSRT:
  VERSIONS = {0x742: b"68243353AG", 0x744: b"68309533AA", 0x747: b"68252642AF", 0x753: b"68251506AF",
              0x75a: b"68252416AL", 0x7e0: b"68277171AG ", 0x7e1: b"05035476AE"}

  def test_records(self):
    assert CarInterface.get_params(CAR.JEEP_GRAND_CHEROKEE_SRT_2016, gen_empty_fingerprint(), [], False, False).dashcamOnly

  # the airbag is only on the normal car's list and the brakes are on both, so neither costs the normal car its match
  @pytest.mark.parametrize("versions, match", [
    (VERSIONS, (True, {CAR.JEEP_GRAND_CHEROKEE_SRT_2016})),
    ({0x744: b"68309533AA", 0x7e0: b"05035920AE "}, (False, {CAR.JEEP_GRAND_CHEROKEE})),
    ({0x742: b"68302211AC", 0x747: b"68252642AF", 0x7e0: b"05035920AE "}, (False, {CAR.JEEP_GRAND_CHEROKEE})),
  ])
  def test_shared_versions(self, versions, match):
    car_fw = [car.CarParams.CarFw(address=address, brand="chrysler", fwVersion=fw) for address, fw in versions.items()]

    assert match_fw_to_car(car_fw, "", log=False) == match

  def test_unlisted(self):
    # by part numbers it isn't taken for the normal car, which has the same airbag and brakes
    others = {platform: fws for platform, fws in FW_VERSIONS.items() if platform != CAR.JEEP_GRAND_CHEROKEE_SRT_2016}

    assert match_fw_to_car_fuzzy({(address, None): {fw} for address, fw in self.VERSIONS.items()}, "", others) == set()
