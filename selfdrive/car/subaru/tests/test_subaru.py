import itertools
import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from panda import Panda
from openpilot.common.params import Params
from openpilot.selfdrive.car.subaru.carcontroller import CarController
from openpilot.selfdrive.car.subaru.carstate import CarState
from openpilot.selfdrive.car.subaru.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.subaru.interface import CarInterface
from openpilot.selfdrive.car.subaru.values import CAR, DBC, FW_QUERY_CONFIG, GLOBAL_ES_ADDR, CanBus, SubaruFlags
from openpilot.selfdrive.pandad import can_list_to_can_capnp

Ecu = car.CarParams.Ecu
GearShifter = car.CarState.GearShifter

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


class TestSubaruGear:
  # raw Transmission.Gear values on platforms with the global DBC
  PARK, REVERSE, NEUTRAL, DRIVE = 4, 3, 2, 121
  MANUAL_STEPS = [129 + 8 * step for step in range(1, 9)]  # simulated CVT steps 1-8, reported in manual (paddle) mode

  def _gear_shifter(self, platform, raw_gear):
    CI = CarInterface(CarInterface.get_non_essential_params(platform), CarController, CarState)
    msg = CANPacker(DBC[platform]["pt"]).make_can_msg("Transmission", CanBus.main, {"Gear": raw_gear})
    return CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([msg])]).gearShifter

  def test_drive_and_manual_mode_are_drive(self):
    # openpilot raises wrongGear for anything but drive, so manual mode must not decode to something else
    for platform in CAR:
      if platform.config.flags & (SubaruFlags.PREGLOBAL | SubaruFlags.HYBRID):
        continue
      for raw in (self.DRIVE, *self.MANUAL_STEPS):
        assert self._gear_shifter(platform, raw) == GearShifter.drive, (platform, raw)

  def test_other_gears_are_not_drive(self):
    for gear, raw in ((GearShifter.park, self.PARK), (GearShifter.reverse, self.REVERSE),
                      (GearShifter.neutral, self.NEUTRAL), (GearShifter.unknown, 0), (GearShifter.unknown, 200)):
      assert self._gear_shifter(CAR.SUBARU_OUTBACK, raw) == gear, raw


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


class TestSubaruAngleSteering:
  def test_safety_param(self):
    CP = CarInterface.get_non_essential_params(CAR.SUBARU_CROSSTREK_2025)
    assert CP.safetyConfigs[0].safetyParam == Panda.FLAG_SUBARU_GEN2 | Panda.FLAG_SUBARU_LKAS_ANGLE

  def test_waits_for_the_driver(self):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.SUBARU_CROSSTREK_2025), CarController, CarState)
    CI.update(car.CarControl.new_message(), [])

    def angles(pressed, frames, active=True, wheel=10.):
      CI.CS.out = car.CarState.new_message(steeringAngleDeg=wheel, vEgo=20., vEgoRaw=20., steeringPressed=pressed).as_reader()
      CC = car.CarControl.new_message(enabled=True, latActive=active).as_reader()
      return [CI.apply(CC, 0)[0].steeringAngleDeg for _ in range(frames)]

    # it doesn't start while the driver steers
    assert angles(True, 20) == [10.] * 20

    # once the driver lets go, one more command holds the measured angle
    released = angles(False, 20)
    assert released[1] == 10. and released[-1] < released[4] < 10.

    # the driver steering later doesn't stop it
    assert angles(True, 20)[-1] < released[-1]

    # it waits again after a stop
    angles(False, 4, active=False)
    assert angles(True, 20)[-1] == 10.

    # it doesn't start while the wheel is turned further than the panda allows, about 22 degrees at this speed
    angles(False, 4, active=False, wheel=40.)
    assert angles(False, 20, wheel=40.) == [40.] * 20
    assert angles(False, 20)[-1] < 10.

  @pytest.mark.parametrize("release", [False, True])
  def test_records_on_a_release(self, release):
    Params().put_bool("IsReleaseBranch", release)

    for platform in CAR:
      if platform.config.flags & SubaruFlags.LKAS_ANGLE:
        CP = CarInterface.get_non_essential_params(platform)
        assert CP.dashcamOnly == (release or platform != CAR.SUBARU_CROSSTREK_2025), platform
