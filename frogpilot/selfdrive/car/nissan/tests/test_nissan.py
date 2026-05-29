import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.fw_query_definitions import StdQueries
from openpilot.selfdrive.car.fw_versions import get_fw_versions, match_fw_to_car
from openpilot.selfdrive.car.isotp_parallel_query import IsoTpParallelQuery
from openpilot.selfdrive.car.nissan.carcontroller import CarController
from openpilot.selfdrive.car.nissan.carstate import TORQUE_SAMPLES, CarState
from openpilot.selfdrive.car.nissan.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.nissan.interface import CarInterface
from openpilot.selfdrive.car.nissan.values import CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp

ENGINE_ADDRESS = (0x7e0, None)
ENGINE_RESPONSE_ADDRESS = 0x7e8


class TestNissanFirmware:
  def test_newer_altima_engine(self, mocker):
    set_obd_multiplexing = mocker.patch("openpilot.selfdrive.car.fw_versions.set_obd_multiplexing")
    versions = {(address, sub_address): fw_versions[-1] for (_, address, sub_address), fw_versions in FW_VERSIONS[CAR.NISSAN_ALTIMA].items()}

    def get_data(query, timeout):
      # Without comma power nothing answers at the OBD port
      if query.bus != 1 or set_obd_multiplexing.call_args.args[1]:
        return {}

      answers = dict(versions)
      if query.request != [StdQueries.MANUFACTURER_SOFTWARE_VERSION_REQUEST] or query.msg_addrs[ENGINE_ADDRESS] != ENGINE_RESPONSE_ADDRESS:
        del answers[ENGINE_ADDRESS]

      return {address: answers[address] for address in query.msg_addrs.keys() & answers.keys()}

    mocker.patch.object(IsoTpParallelQuery, "get_data", get_data)

    exact_match, candidates = match_fw_to_car(get_fw_versions(None, None, "nissan"), "")

    assert exact_match
    assert candidates == {CAR.NISSAN_ALTIMA}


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

  @pytest.mark.parametrize("driver_torque, max_torque", [(0., 1.), (-2.3, 0.22), (5., 0.2)])
  def test_max_torque(self, candidate, driver_torque, max_torque):
    CI, packer = self.setup_car(candidate)
    parser = CANParser(DBC[candidate]["pt"], [("LKAS", 0)], 0)

    CC = car.CarControl.new_message()
    CC.latActive = True

    for _ in range(TORQUE_SAMPLES):
      can = [packer.make_can_msg("STEER_TORQUE_SENSOR", 0, {"STEER_TORQUE_DRIVER": driver_torque})]
      CI.update(CC, [can_list_to_can_capnp(can)])

    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert parser.vl["LKAS"]["MAX_TORQUE"] == pytest.approx(max_torque)
