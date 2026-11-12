import itertools
import unittest

from opendbc.can import CANPacker
from opendbc.car import Bus, structs
from opendbc.car.fw_versions import match_fw_to_car
from opendbc.car.subaru.fingerprints import FW_VERSIONS
from opendbc.car.subaru.interface import CarInterface
from opendbc.car.subaru.values import CAR, DBC, GLOBAL_ES_ADDR, CanBus, SubaruFlags, match_fw_to_car_fuzzy
Ecu = structs.CarParams.Ecu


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
