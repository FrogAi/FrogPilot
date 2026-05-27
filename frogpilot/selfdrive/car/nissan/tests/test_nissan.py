import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.nissan.carcontroller import CarController
from openpilot.selfdrive.car.nissan.carstate import CarState
from openpilot.selfdrive.car.nissan.interface import CarInterface
from openpilot.selfdrive.car.nissan.values import CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp


@pytest.mark.parametrize("candidate", [CAR.NISSAN_ALTIMA, CAR.NISSAN_LEAF])
class TestNissanSteering:
  def setup_car(self, candidate):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], experimental_long=False, docs=False)

    return CarInterface(CP, CarController, CarState), CANPacker(DBC[candidate]["pt"])

  @pytest.mark.parametrize("status, fault", [(6, False), (9, True)])
  def test_fault(self, candidate, status, fault):
    CI, packer = self.setup_car(candidate)

    can = [packer.make_can_msg("STEER_TORQUE_SENSOR", 0, {"LKAS_STATUS": status})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.steerFaultTemporary == fault
