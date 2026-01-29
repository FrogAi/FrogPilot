import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.tesla.carcontroller import CarController
from openpilot.selfdrive.car.tesla.carstate import CarState
from openpilot.selfdrive.car.tesla.interface import CarInterface
from openpilot.selfdrive.car.tesla.radar_interface import RADAR_MSG_COUNT, RADAR_START_ADDR, RadarInterface
from openpilot.selfdrive.car.tesla.values import CANBUS, CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp

EventName = car.CarEvent.EventName


class TestTeslaFingerprint:
  def test_radar_detection(self):
    # Test radar availability detection for cars with radar DBC defined
    for radar in (True, False):
      fingerprint = gen_empty_fingerprint()
      if radar:
        fingerprint[1][RADAR_START_ADDR] = 8
      CP = CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False)
      assert CP.radarUnavailable != radar


class TestTeslaEvents:
  def get_events(self, message, bus, values, has_setting=True):
    fingerprint = gen_empty_fingerprint()
    if has_setting:
      fingerprint[CANBUS.autopilot_party][0x293] = 8
    CP = CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False)

    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    updates = [CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg(message, bus, values)])]) for _ in range(2)]
    return [[event.name for event in CS.events] for CS in updates]

  @pytest.mark.parametrize("has_setting, enabled, refused", [(True, 0, False), (True, 1, True), (False, 1, False)])
  def test_autosteer(self, has_setting, enabled, refused):
    first, second = self.get_events("DAS_settings", CANBUS.autopilot_party, {"DAS_autosteerEnabled": enabled}, has_setting)

    assert (EventName.invalidAutosteerSetting in first) == (EventName.invalidAutosteerSetting in second) == refused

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


class TestTeslaRadar:
  @pytest.mark.parametrize("signal, error", [
    ("sensorBlocked", "fault"),
    ("shortTermUnavailable", "radarUnavailableTemporary"),
    ("vehDynamicsError", "fault"),
  ])
  def test_errors(self, signal, error):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][RADAR_START_ADDR] = 8
    CP = CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False)
    packer = CANPacker(DBC[CP.carFingerprint]["radar"])

    messages = [packer.make_can_msg("RadarStatus", 1, {signal: 1})]
    for i in range(RADAR_MSG_COUNT // 2):
      messages += [packer.make_can_msg(f"RadarPoint{i}_A", 1, {}), packer.make_can_msg(f"RadarPoint{i}_B", 1, {})]

    radar = RadarInterface(CP).update([can_list_to_can_capnp(messages)])

    assert [str(e) for e in radar.errors] == [error]
