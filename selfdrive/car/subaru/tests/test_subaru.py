import itertools
import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car.subaru.carcontroller import CarController
from openpilot.selfdrive.car.subaru.carstate import CarState
from openpilot.selfdrive.car.subaru.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.subaru.interface import CarInterface
from openpilot.selfdrive.car.subaru.values import CanBus, CAR, DBC, FW_QUERY_CONFIG, GLOBAL_ES_ADDR, SubaruFlags
from openpilot.selfdrive.pandad import can_list_to_can_capnp

Ecu = car.CarParams.Ecu

ECU_NAME = {v: k for k, v in Ecu.schema.enumerants.items()}


class TestSubaruFingerprint:
  def test_fw_version_format(self):
    for platform, fws_per_ecu in FW_VERSIONS.items():
      for (ecu, _, _), fws in fws_per_ecu.items():
        fw_size = len(fws[0])
        for fw in fws:
          assert len(fw) == fw_size, f"{platform} {ecu}: {len(fw)} {fw_size}"

  def test_fuzzy_match(self):
    # every mix of the listed brake, steering, and camera versions is one platform, also while the camera starts
    for platform, fws_per_ecu in FW_VERSIONS.items():
      ecus = [ecu for ecu in fws_per_ecu if ecu[0] not in (Ecu.engine, Ecu.transmission)]
      for fws in itertools.product(*(fws_per_ecu[ecu] for ecu in ecus)):
        live_fw = {ecu[1:]: {fw} for ecu, fw in zip(ecus, fws, strict=True)}
        assert FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS) == {platform}

        camera_fw, = live_fw[(GLOBAL_ES_ADDR, None)]
        live_fw[(GLOBAL_ES_ADDR, None)] = {camera_fw[:len(camera_fw) // 2] + bytes(len(camera_fw) // 2)}
        assert FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS) == {platform}

  def test_fuzzy_match_unlisted_versions(self):
    for platform, fws_per_ecu in FW_VERSIONS.items():
      live_fw = {ecu[1:]: {fws[0]} for ecu, fws in fws_per_ecu.items() if ecu[0] not in (Ecu.engine, Ecu.transmission)}
      for ecu, fws in fws_per_ecu.items():
        if ecu[0] in (Ecu.engine, Ecu.transmission):
          continue

        # the camera's second half still counts when it isn't zeros
        fw = fws[0][:len(fws[0]) // 2] + b"\xff" * (len(fws[0]) // 2)
        assert FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fw | {ecu[1:]: {fw}}, "", FW_VERSIONS) == set(), (platform, ecu)

        # only Gen2 cars may miss their steering
        can_miss = ecu[0] == Ecu.eps and platform.config.flags & SubaruFlags.GLOBAL_GEN2
        assert FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fw | {ecu[1:]: set()}, "", FW_VERSIONS) == ({platform} if can_miss else set()), (platform, ecu)


class TestSubaruCruise:
  @pytest.mark.parametrize("platform, bus", [(CAR.SUBARU_CROSSTREK_2025, CanBus.alt), (CAR.SUBARU_FORESTER_2022, CanBus.camera)])
  @pytest.mark.parametrize("es_brake, es_status", [(1, 0), (0, 1)])
  def test_braking_at_a_stop(self, platform, bus, es_brake, es_status):
    # ES_Brake can stay high, ES_Status falls
    CI = CarInterface(CarInterface.get_non_essential_params(platform), CarController, CarState)
    packer = CANPacker(DBC[platform]["pt"])

    can = [packer.make_can_msg("ES_Brake", bus, {"Cruise_Activated": es_brake}),
           packer.make_can_msg("ES_Status", bus, {"Cruise_Activated": es_status}),
           packer.make_can_msg("ES_DashStatus", CanBus.camera, {"Cruise_On": 1})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.cruiseState.available
    assert CS.cruiseState.enabled == bool(es_status)


class TestSubaruSteeringAngle:
  @pytest.mark.parametrize("platform, message, other", [
    (CAR.SUBARU_CROSSTREK_2025, "Steering_2", "Steering_Torque"),
    (CAR.SUBARU_OUTBACK, "Steering_Torque", "Steering_2"),
  ])
  def test_angle_and_rate(self, platform, message, other):
    # Steering_Torque's angle is always zero on newer angle LKAS cars
    CI = CarInterface(CarInterface.get_non_essential_params(platform), CarController, CarState)
    packer = CANPacker(DBC[platform]["pt"])

    for angle, rate in ((10., 0.), (11., 50.)):
      can = [packer.make_can_msg(message, CanBus.main, {"Steering_Angle": angle}), packer.make_can_msg(other, CanBus.main, {})]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

      assert CS.steeringAngleDeg == pytest.approx(angle, abs=0.02)
      assert CS.steeringRateDeg == pytest.approx(rate, abs=1.)

