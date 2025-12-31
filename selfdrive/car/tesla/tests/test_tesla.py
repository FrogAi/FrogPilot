import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.tesla.carcontroller import CarController
from openpilot.selfdrive.car.tesla.carstate import CarState
from openpilot.selfdrive.car.tesla.interface import CarInterface
from openpilot.selfdrive.car.tesla.values import CANBUS, CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp

EventName = car.CarEvent.EventName


class TestTeslaEvents:
  def get_events(self, message, bus, values):
    CP = CarInterface.get_params(CAR.TESLA_MODEL_3, gen_empty_fingerprint(), [], False, False)

    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    updates = [CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg(message, bus, values)])]) for _ in range(2)]
    return [[event.name for event in CS.events] for CS in updates]

  @pytest.mark.parametrize("values, disengages", [
    ({"EPAS3S_handsOnLevel": 2}, False),
    ({"EPAS3S_handsOnLevel": 3}, True),
    ({"EPAS3S_eacErrorCode": 9, "EPAS3S_eacStatus": 0}, True),
    ({"EPAS3S_eacErrorCode": 9, "EPAS3S_eacStatus": 1}, False),
  ])
  def test_steering_disengage(self, values, disengages):
    first, second = self.get_events("EPAS3S_sysStatus", CANBUS.party, values)

    assert (EventName.steerDisengage in first) == disengages
    assert EventName.steerDisengage not in second

  @pytest.mark.parametrize("control_type, active", [(1, False), (2, True)])
  def test_stock_lkas(self, control_type, active):
    first, second = self.get_events("DAS_steeringControl", CANBUS.autopilot_party, {"DAS_steeringControlType": control_type})

    assert (EventName.stockLkas in first) == (EventName.stockLkas in second) == active
