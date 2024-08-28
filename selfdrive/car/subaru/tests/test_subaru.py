from cereal import car
import itertools
from openpilot.selfdrive.car.subaru.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.subaru.values import FW_QUERY_CONFIG, GLOBAL_ES_ADDR, SubaruFlags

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

