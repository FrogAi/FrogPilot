import itertools
import unittest

from opendbc.car import structs
from opendbc.car.fw_versions import match_fw_to_car
from opendbc.car.subaru.fingerprints import FW_VERSIONS
from opendbc.car.subaru.values import GLOBAL_ES_ADDR, SubaruFlags, match_fw_to_car_fuzzy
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
