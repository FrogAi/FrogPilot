from operator import attrgetter

import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.rivian.carcontroller import CarController
from openpilot.selfdrive.car.rivian.carstate import CarState
from openpilot.selfdrive.car.rivian.interface import CarInterface
from openpilot.selfdrive.car.rivian.values import CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp

GearShifter = car.CarState.GearShifter

DOORS_CLOSED = {"DriverDoor": 2, "FrontPassengerDoor": 2, "RearDriverDoor": 2, "RearPassengerDoor": 2}


def decode(sends, message, bus):
  parser = CANParser(DBC[CAR.RIVIAN_R1_GEN1]["pt"], [(message, 0)], bus)
  parser.update_strings([can_list_to_can_capnp(sends)])

  return parser.vl_all[message]


def get_params(experimental_long=False):
  return CarInterface.get_params(CAR.RIVIAN_R1_GEN1, gen_empty_fingerprint(), [], experimental_long=experimental_long, docs=False)


def setup_car(**kwargs):
  CP = get_params(**kwargs)

  return CarInterface(CP, CarController, CarState), CANPacker(DBC[CP.carFingerprint]["pt"])


def update(CI, CC, can):
  return CI.update(CC, [can_list_to_can_capnp(can)])


class TestRivianController:
  def test_cancel(self):
    CI, packer = setup_car()

    statuses = []
    for cancel in [True] * 6 + [False, True]:
      CC = car.CarControl.new_message(cruiseControl={"cancel": cancel})
      update(CI, CC, [packer.make_can_msg("VDM_AdasSts", 0, {"VDM_AdasInterfaceStatus": 2})])
      _, sends = CI.apply(CC.as_reader(), 0)

      statuses += decode(sends, "VDM_AdasSts", 2)["VDM_AdasInterfaceStatus"]

    assert statuses == [1, 1, 1, 1, 1, 0, 2, 1]

  def test_wheel_touch(self):
    CI, _ = setup_car()

    hands_on = []
    for enabled in [True] * 5 + [False] * 5:
      CC = car.CarControl.new_message(enabled=enabled)
      update(CI, CC, [])
      _, sends = CI.apply(CC.as_reader(), 0)

      hands_on += decode(sends, "SCCM_WheelTouch", 2)["SCCM_WheelTouch_HandsOn"]

    assert hands_on == [1, 0]


class TestRivianState:
  @pytest.mark.parametrize("message, bus, values, field, value", [
    ("ACM_AebRequest", 2, {"ACM_EnableRequest": 1}, "stockAeb", True),
    ("ACM_Status", 2, {"ACM_FaultStatus": 1}, "accFaulted", True),
    ("ACM_Status", 2, {"ACM_FeatureStatus": 1}, "cruiseState.enabled", True),
    ("ACM_Status", 2, {"ACM_FeatureStatus": 2}, "cruiseState.enabled", False),
    ("EPAS_AdasStatus", 0, {"EPAS_EacErrorCode": 1}, "steerFaultTemporary", True),
    ("EPAS_AdasStatus", 0, {"EPAS_InternalSas": -45.2}, "steeringAngleDeg", -45.2),
    ("EPAS_SystemStatus", 0, {"EPAS_TorsionBarTorque": -1.5}, "steeringTorque", -1.5),
    ("IndicatorLights", 1, DOORS_CLOSED, "doorOpen", False),
    ("IndicatorLights", 1, {**DOORS_CLOSED, "RearPassengerDoor": 1}, "doorOpen", True),
    ("IndicatorLights", 1, {"TurnLightLeft": 1}, "leftBlinker", True),
    ("IndicatorLights", 1, {"TurnLightRight": 2}, "rightBlinker", True),
    ("RCM_Status", 0, {"RCM_Status_IND_WARN_BELT_DRIVER": 1}, "seatbeltUnlatched", True),
    ("VDM_PropStatus", 0, {"VDM_AcceleratorPedalPosition": 0.1}, "gasPressed", True),
    ("VDM_PropStatus", 0, {"VDM_Prndl_Status": 4}, "gearShifter", GearShifter.drive),
    ("iBESP2", 0, {"iBESP2_BrakePedalApplied": 1}, "brakePressed", True),
  ])
  def test_signals(self, message, bus, values, field, value):
    CI, packer = setup_car()

    CS = update(CI, car.CarControl.new_message(), [packer.make_can_msg(message, bus, values)])

    assert attrgetter(field)(CS) == pytest.approx(value, abs=1e-4)
