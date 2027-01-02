from operator import attrgetter

import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.fw_versions import match_fw_to_car
from openpilot.selfdrive.car.interfaces import get_torque_params
from openpilot.selfdrive.car.rivian.carcontroller import CarController
from openpilot.selfdrive.car.rivian.carstate import CarState
from openpilot.selfdrive.car.rivian.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.rivian.interface import CarInterface
from openpilot.selfdrive.car.rivian.values import CAR, DBC, WMI, CarControllerParams, ModelLine, ModelYear, RivianSafetyFlags, match_fw_to_car_fuzzy
from openpilot.selfdrive.car.tests import test_lateral_limits
from openpilot.selfdrive.controls.lib.drive_helpers import V_CRUISE_MAX
from openpilot.selfdrive.pandad import can_list_to_can_capnp

GearShifter = car.CarState.GearShifter

WHEEL_TOUCH_ADDRESS = 0x321

DOORS_CLOSED = {"DriverDoor": 2, "FrontPassengerDoor": 2, "RearDriverDoor": 2, "RearPassengerDoor": 2}

# What the car sends, by bus
MESSAGES = {
  0: ["EPAS_AdasStatus", "EPAS_SystemStatus", "ESP_Status", "RCM_Status", "SCCM_WheelTouch", "VDM_AdasSts", "VDM_PropStatus", "iBESP2"],
  1: ["Cluster", "IndicatorLights"],
  2: ["ACM_AebRequest", "ACM_Status", "ACM_lkaHbaCmd"],
}


def decode(sends, message, bus):
  parser = CANParser(DBC[CAR.RIVIAN_R1]["pt"], [(message, 0)], bus)
  parser.update_strings([can_list_to_can_capnp(sends)])

  return parser.vl_all[message]


def get_params(docs=False, experimental_long=False, gen2=False):
  fingerprint = gen_empty_fingerprint()
  if not gen2:
    fingerprint[0][WHEEL_TOUCH_ADDRESS] = 7

  return CarInterface.get_params(CAR.RIVIAN_R1, fingerprint, [], experimental_long=experimental_long, docs=docs)


def setup_car(**kwargs):
  CP = get_params(**kwargs)

  return CarInterface(CP, CarController, CarState), CANPacker(DBC[CP.carFingerprint]["pt"])


def update(CI, CC, can):
  return CI.update(CC, [can_list_to_can_capnp(can)])


class TestRivianController:
  def test_accel(self):
    CI, _ = setup_car(experimental_long=True)

    for accel, sent in ((-5., -3.5), (3., 2.)):
      CC = car.CarControl.new_message(enabled=True, actuators={"accel": accel})
      update(CI, CC, [])
      _, sends = CI.apply(CC.as_reader(), 0)

      assert decode(sends, "ACM_longitudinalRequest", 0)["ACM_AccelerationRequest"] == pytest.approx([sent]), accel

  def test_cancel(self):
    CI, packer = setup_car(experimental_long=True)

    statuses = []
    for cancel in [True] * 6 + [False, True]:
      CC = car.CarControl.new_message(cruiseControl={"cancel": cancel})
      update(CI, CC, [packer.make_can_msg("VDM_AdasSts", 0, {"VDM_AdasInterfaceStatus": 2})])
      _, sends = CI.apply(CC.as_reader(), 0)

      statuses += decode(sends, "VDM_AdasSts", 2)["VDM_AdasInterfaceStatus"]

    assert statuses == [1, 1, 1, 1, 1, 0, 2, 1]

  @pytest.mark.parametrize("gen2", [False, True])
  def test_driver_override(self, gen2):
    CI, packer = setup_car(gen2=gen2)
    CC = car.CarControl.new_message(enabled=True, latActive=True, actuators={"steer": 1.})

    for hands_on_level, steering in ((1, True), (2, gen2), (3, gen2), (1, True)):
      update(CI, CC, [packer.make_can_msg("EPAS_SystemStatus", 0, {"EPAS_HandsOnLevel": hands_on_level, "EPAS_TorsionBarTorque": 0})])
      _, sends = CI.apply(CC.as_reader(), 0)

      command = decode(sends, "ACM_lkaHbaCmd", 0)

      assert command["ACM_lkaActToi"] == [steering], hands_on_level
      assert (command["ACM_lkaStrToqReq"][0] > 0) == steering, hands_on_level

  def test_late_cruise_status(self):
    CI, packer = setup_car()
    CC = car.CarControl.new_message()

    update(CI, CC, [packer.make_can_msg("VDM_AdasSts", 0, {"VDM_AdasStatus_Counter": counter}) for counter in (3, 4)])
    _, sends = CI.apply(CC.as_reader(), 0)

    assert decode(sends, "VDM_AdasSts", 2)["VDM_AdasStatus_Counter"] == [3, 4]

  @pytest.mark.parametrize("speed, steer_max", [(9., 350), (17., 250)])
  def test_steer_max(self, speed, steer_max):
    CI, packer = setup_car()

    for direction in (-1, 1):
      CC = car.CarControl.new_message(enabled=True, latActive=True, actuators={"steer": direction})
      for _ in range(200):
        update(CI, CC, [packer.make_can_msg("ESP_Status", 0, {"ESP_Vehicle_Speed": speed * CV.MS_TO_KPH})])
        actuators, sends = CI.apply(CC.as_reader(), 0)

      assert actuators.steer == direction
      assert decode(sends, "ACM_lkaHbaCmd", 0)["ACM_lkaStrToqReq"] == [direction * steer_max]

  def test_wheel_touch(self):
    CI, _ = setup_car()

    hands_on = []
    for enabled in [True] * 5 + [False] * 5:
      CC = car.CarControl.new_message(enabled=enabled)
      update(CI, CC, [])
      _, sends = CI.apply(CC.as_reader(), 0)

      hands_on += decode(sends, "SCCM_WheelTouch", 2)["SCCM_WheelTouch_HandsOn"]

    assert hands_on == [1, 0]


class TestRivianFingerprint:
  def test_custom_fuzzy_fingerprinting(self, subtests):
    for platform in CAR:
      with subtests.test(platform=platform.name):
        for wmi in WMI:
          for line in ModelLine:
            for year in ModelYear:
              for bad in (True, False):
                vin = ["0"] * 17
                vin[:3] = wmi
                vin[3] = line.value
                vin[9] = year.value
                if bad:
                  vin[3] = "Z"
                vin = "".join(vin)

                matches = match_fw_to_car_fuzzy({}, vin, FW_VERSIONS)
                should_match = year in platform.config.years and not bad
                assert (matches == {platform}) == should_match, "Bad match"

  def test_vin_without_known_firmware(self):
    car_fw = [car.CarParams.CarFw(ecu="eps", fwVersion=b"R1TS_v9.9.9(99),9.9.9\x00", address=0x733, brand="rivian")]

    assert match_fw_to_car(car_fw, "7FCT00000P0000000") == (False, {CAR.RIVIAN_R1})


class TestRivianInterface:
  @pytest.mark.parametrize("experimental_long, gen2, safety_param", [
    (False, False, 0), (True, False, RivianSafetyFlags.LONG_CONTROL.value), (True, True, 0)])
  def test_experimental_long(self, experimental_long, gen2, safety_param):
    CP = get_params(experimental_long=experimental_long, gen2=gen2)

    assert CP.openpilotLongitudinalControl == bool(safety_param)
    assert CP.safetyConfigs[0].safetyParam == safety_param

  def test_gen2_only_records(self):
    assert not get_params().dashcamOnly
    assert get_params(gen2=True).dashcamOnly

    # The list of supported cars is made without a fingerprint
    assert not get_params(docs=True, gen2=True).dashcamOnly

  def test_lateral_limits(self):
    # test_lateral_limits.py skips cars that only record, and this one looks like a 2025 car without a fingerprint
    torque_params = get_torque_params()[CAR.RIVIAN_R1]

    up_jerk, down_jerk = test_lateral_limits.TestLateralLimits.calculate_0_5s_jerk(CarControllerParams, torque_params)

    assert up_jerk <= test_lateral_limits.MAX_LAT_JERK_UP + test_lateral_limits.MAX_LAT_JERK_UP_TOLERANCE
    assert down_jerk <= test_lateral_limits.MAX_LAT_JERK_DOWN
    assert torque_params["MAX_LAT_ACCEL_MEASURED"] <= test_lateral_limits.MAX_LAT_ACCEL


class TestRivianState:
  def test_can_valid(self):
    CI, packer = setup_car()
    CC = car.CarControl.new_message()

    can = [packer.make_can_msg(message, bus, {}) for bus, messages in MESSAGES.items() for message in messages]
    for _ in range(10):
      CS = update(CI, CC, can)

    assert CS.canValid

  @pytest.mark.parametrize("experimental_long, set_speed", [(False, -1.), (True, V_CRUISE_MAX * CV.KPH_TO_MS)])
  def test_set_speed(self, experimental_long, set_speed):
    CI, _ = setup_car(experimental_long=experimental_long)

    CS = update(CI, car.CarControl.new_message(), [])

    assert CS.cruiseState.speed == pytest.approx(set_speed)

  @pytest.mark.parametrize("message, bus, values, field, value", [
    ("ACM_AebRequest", 2, {"ACM_EnableRequest": 1}, "stockAeb", True),
    ("ACM_Status", 2, {"ACM_FaultStatus": 1}, "accFaulted", True),
    ("ACM_Status", 2, {"ACM_FeatureStatus": 1}, "cruiseState.enabled", True),
    ("ACM_Status", 2, {"ACM_FeatureStatus": 2}, "cruiseState.enabled", False),
    ("Cluster", 1, {"Cluster_Unit": 0, "Cluster_VehicleSpeed": 72}, "vEgoCluster", 20.),
    ("Cluster", 1, {"Cluster_Unit": 1, "Cluster_VehicleSpeed": 50}, "vEgoCluster", 22.352),
    ("EPAS_AdasStatus", 0, {"EPAS_EacErrorCode": 1}, "steerFaultTemporary", True),
    ("EPAS_AdasStatus", 0, {"EPAS_InternalSas": -45.2}, "steeringAngleDeg", -45.2),
    ("EPAS_SystemStatus", 0, {"EPAS_TorsionBarTorque": -1.5}, "steeringTorque", -1.5),
    ("EPAS_SystemStatus", 0, {"H_CAN_EPSS_ToiFlt": 1}, "steerFaultTemporary", True),
    ("IndicatorLights", 1, DOORS_CLOSED, "doorOpen", False),
    ("IndicatorLights", 1, {**DOORS_CLOSED, "RearPassengerDoor": 1}, "doorOpen", True),
    ("IndicatorLights", 1, {"TurnLightLeft": 1}, "leftBlinker", True),
    ("IndicatorLights", 1, {"TurnLightRight": 2}, "rightBlinker", True),
    ("RCM_Status", 0, {"RCM_Status_IND_WARN_BELT_DRIVER": 1}, "seatbeltUnlatched", True),
    ("VDM_AdasSts", 0, {"VDM_AdasFaultStatus": 1}, "accFaulted", False),
    ("VDM_AdasSts", 0, {"VDM_AdasFaultStatus": 2}, "accFaulted", True),
    ("VDM_AdasSts", 0, {"VDM_AdasVehicleHoldStatus": 1}, "cruiseState.standstill", True),
    ("VDM_PropStatus", 0, {"VDM_AcceleratorPedalPosition": 0.1}, "gasPressed", True),
    ("VDM_PropStatus", 0, {"VDM_Prndl_Status": 4}, "gearShifter", GearShifter.drive),
    ("iBESP2", 0, {"iBESP2_BrakePedalApplied": 1}, "brakePressed", True),
  ])
  def test_signals(self, message, bus, values, field, value):
    CI, packer = setup_car()

    CS = update(CI, car.CarControl.new_message(), [packer.make_can_msg(message, bus, values)])

    assert attrgetter(field)(CS) == pytest.approx(value, abs=1e-4)
