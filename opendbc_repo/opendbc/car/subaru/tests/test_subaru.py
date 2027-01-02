import itertools
import unittest

from opendbc.can import CANPacker
from opendbc.car import Bus, structs
from opendbc.car.fw_versions import match_fw_to_car
from opendbc.car.subaru.fingerprints import FW_VERSIONS
from opendbc.car.subaru.interface import CarInterface
from opendbc.car.subaru.values import CAR, DBC, GLOBAL_ES_ADDR, CanBus, SubaruFlags, match_fw_to_car_fuzzy

Ecu = structs.CarParams.Ecu
GearShifter = structs.CarState.GearShifter


class TestSubaruFingerprint(unittest.TestCase):
  def test_fw_version_format(self):
    for platform, fws_per_ecu in FW_VERSIONS.items():
      for (ecu, _, _), fws in fws_per_ecu.items():
        fw_size = len(fws[0])
        for fw in fws:
          assert len(fw) == fw_size, f"{platform} {ecu}: {len(fw)} {fw_size}"

  def test_new_engine_and_transmission_versions(self):
    for platform, fws_per_ecu in FW_VERSIONS.items():
      with self.subTest(platform=platform):
        car_fw = [structs.CarParams.CarFw(ecu=ecu, fwVersion=bytes(5) if ecu in (Ecu.engine, Ecu.transmission) else fws[0], brand="subaru", address=addr)
                  for (ecu, addr, _), fws in fws_per_ecu.items()]
        assert match_fw_to_car(car_fw, "", log=False) == (False, {platform})

  def test_fuzzy_match(self):
    # every mix of the listed brake, steering, and camera versions is one platform, also while the camera starts
    for platform, fws_per_ecu in FW_VERSIONS.items():
      ecus = [ecu for ecu in fws_per_ecu if ecu[0] not in (Ecu.engine, Ecu.transmission)]
      for fws in itertools.product(*(fws_per_ecu[ecu] for ecu in ecus)):
        live_fw = {ecu[1:]: {fw} for ecu, fw in zip(ecus, fws, strict=True)}
        assert match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS) == {platform}

        camera_fw, = live_fw[(GLOBAL_ES_ADDR, None)]
        live_fw[(GLOBAL_ES_ADDR, None)] = {camera_fw[:len(camera_fw) // 2] + bytes(len(camera_fw) // 2)}
        assert match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS) == {platform}

  def test_fuzzy_match_unlisted_versions(self):
    for platform, fws_per_ecu in FW_VERSIONS.items():
      live_fw = {ecu[1:]: {fws[0]} for ecu, fws in fws_per_ecu.items() if ecu[0] not in (Ecu.engine, Ecu.transmission)}
      for ecu, fws in fws_per_ecu.items():
        if ecu[0] in (Ecu.engine, Ecu.transmission):
          continue

        with self.subTest(platform=platform, ecu=ecu):
          # the camera's second half still counts when it isn't zeros
          fw = fws[0][:len(fws[0]) // 2] + b"\xff" * (len(fws[0]) // 2)
          assert match_fw_to_car_fuzzy(live_fw | {ecu[1:]: {fw}}, "", FW_VERSIONS) == set()

          # only Gen2 cars may miss their steering
          can_miss = ecu[0] == Ecu.eps and platform.config.flags & SubaruFlags.GLOBAL_GEN2
          assert match_fw_to_car_fuzzy(live_fw | {ecu[1:]: set()}, "", FW_VERSIONS) == ({platform} if can_miss else set())


class TestSubaruCruise(unittest.TestCase):
  def test_braking_at_a_stop(self):
    # ES_Brake can stay high, ES_Status falls
    for platform, bus in ((CAR.SUBARU_CROSSTREK_2025, CanBus.alt), (CAR.SUBARU_FORESTER_2022, CanBus.camera)):
      for es_brake, es_status in ((1, 0), (0, 1)):
        with self.subTest(platform=platform, es_status=es_status):
          CI = CarInterface(CarInterface.get_non_essential_params(platform))
          packer = CANPacker(DBC[platform][Bus.pt])
          CI.update([])

          CS = CI.update([(0, [packer.make_can_msg("ES_Brake", bus, {"Cruise_Activated": es_brake}),
                               packer.make_can_msg("ES_Status", bus, {"Cruise_Activated": es_status})])])
          assert CS.cruiseState.enabled == bool(es_status)


class TestSubaruAngleSteering(unittest.TestCase):
  def test_waits_for_the_driver(self):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.SUBARU_CROSSTREK_2025))
    CI.update([])

    def angles(pressed, frames, active=True, wheel=10.):
      CI.CS.out = structs.CarState(steeringAngleDeg=wheel, vEgo=20., vEgoRaw=20., steeringPressed=pressed).as_reader()
      CC = structs.CarControl(enabled=True, latActive=active).as_reader()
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


class TestSubaruGear(unittest.TestCase):
  # raw Transmission.Gear values on platforms with the global DBC
  PARK, REVERSE, NEUTRAL, DRIVE = 4, 3, 2, 121
  MANUAL_STEPS = [129 + 8 * step for step in range(1, 9)]  # simulated CVT steps 1-8, reported in manual (paddle) mode

  def _gear_shifter(self, platform, raw_gear):
    CI = CarInterface(CarInterface.get_non_essential_params(platform))
    packer = CANPacker(DBC[platform][Bus.pt])
    CI.update([])  # register the signals before feeding CAN
    msg = packer.make_can_msg("Transmission", 0, {"Gear": raw_gear})
    return CI.update([(0, [msg])]).gearShifter

  def test_drive_and_manual_mode_are_drive(self):
    # openpilot raises wrongGear for anything but drive, so manual mode must not decode to something else
    for platform in CAR:
      if CarInterface.get_non_essential_params(platform).flags & (SubaruFlags.PREGLOBAL | SubaruFlags.HYBRID):
        continue
      for raw in (self.DRIVE, *self.MANUAL_STEPS):
        with self.subTest(platform=platform, raw=raw):
          assert self._gear_shifter(platform, raw) == GearShifter.drive

  def test_other_gears_are_not_drive(self):
    for gear, raw in ((GearShifter.park, self.PARK), (GearShifter.reverse, self.REVERSE),
                      (GearShifter.neutral, self.NEUTRAL), (GearShifter.unknown, 0), (GearShifter.unknown, 200)):
      with self.subTest(gear=gear, raw=raw):
        assert self._gear_shifter(CAR.SUBARU_OUTBACK, raw) == gear
