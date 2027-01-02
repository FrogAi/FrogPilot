import unittest

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, gen_empty_fingerprint
from opendbc.car.rivian.fingerprints import FW_VERSIONS
from opendbc.car.rivian.interface import CarInterface
from opendbc.car.rivian.values import CAR, DBC, WMI, ModelLine, ModelYear, match_fw_to_car_fuzzy
from opendbc.car.structs import CarControl


class TestRivian(unittest.TestCase):
  def test_custom_fuzzy_fingerprinting(self):
    for platform in CAR:
      with self.subTest(platform=platform.name):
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

  def test_driver_override(self):
    CC = CarControl(enabled=True, latActive=True, actuators={"torque": 1.0}).as_reader()
    packer = CANPacker(DBC[CAR.RIVIAN_R1][Bus.pt])

    for gen2 in (False, True):
      fingerprint = gen_empty_fingerprint()
      if not gen2:
        fingerprint[0][0x321] = 7

      CI = CarInterface(CarInterface.get_params(CAR.RIVIAN_R1, fingerprint, [], False, False, docs=False))
      sent = CANParser(DBC[CAR.RIVIAN_R1][Bus.pt], [("ACM_lkaHbaCmd", 100)], 0)

      CI.update([])  # registers the messages to parse
      for hands_on_level, steering in ((1, True), (2, gen2), (3, gen2), (1, True)):
        CI.update([(0, [packer.make_can_msg("EPAS_SystemStatus", 0, {"EPAS_HandsOnLevel": hands_on_level, "EPAS_TorsionBarTorque": 0})])])
        sent.update([(0, CI.apply(CC, 0)[1])])

        assert (sent.vl["ACM_lkaHbaCmd"]["ACM_lkaActToi"] == 1) == steering, (gen2, hands_on_level)
        assert (sent.vl["ACM_lkaHbaCmd"]["ACM_lkaStrToqReq"] > 0) == steering, (gen2, hands_on_level)
