import pytest

from cereal import car
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.chrysler.interface import CarInterface
from openpilot.selfdrive.car.chrysler.values import CAR
from openpilot.selfdrive.car.fw_versions import match_fw_to_car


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
