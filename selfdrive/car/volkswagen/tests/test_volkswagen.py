import pytest
import random
import re

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.common.conversions import Conversions as CV
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.volkswagen.carcontroller import CarController
from openpilot.selfdrive.car.volkswagen.carstate import CarState
from openpilot.selfdrive.car.volkswagen.interface import CarInterface
from openpilot.selfdrive.car.volkswagen.values import CAR, DBC, FW_QUERY_CONFIG, WMI
from openpilot.selfdrive.car.volkswagen.fingerprints import FW_VERSIONS
from openpilot.selfdrive.pandad import can_list_to_can_capnp

Ecu = car.CarParams.Ecu

CHASSIS_CODE_PATTERN = re.compile('[A-Z0-9]{2}')
# TODO: determine the unknown groups
SPARE_PART_FW_PATTERN = re.compile(b'\xf1\x87(?P<gateway>[0-9][0-9A-Z]{2})(?P<unknown>[0-9][0-9A-Z][0-9])(?P<unknown2>[0-9A-Z]{2}[0-9])([A-Z0-9]| )')


class TestVolkswagenCarState:
  def setup_car(self, candidate):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], experimental_long=False, docs=False)

    return CarInterface(CP, CarController, CarState), CANPacker(DBC[candidate]["pt"])

  def test_dash_speed(self):
    CI, packer = self.setup_car(CAR.VOLKSWAGEN_GOLF_MK7)

    can = [packer.make_can_msg("Kombi_01", 0, {"KBI_angez_Geschw": 104})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.vEgoCluster == pytest.approx(104 * CV.KPH_TO_MS, abs=0.01)

  def test_ev_gear(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][0x187] = 8

    CP = CarInterface.get_params(CAR.VOLKSWAGEN_GOLF_MK7, fingerprint, [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)

    # The bit next to the gear is a fault, and not part of it
    can = [CANPacker(DBC[CP.carFingerprint]["pt"]).make_can_msg("Motor_EV_01", 0, {"MO_Waehlpos": 5, "MO_Fehler_NTKreis": 1})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.gearShifter == "drive"

  @pytest.mark.parametrize("value", [3])
  def test_pq_distance_button(self, value):
    CI, packer = self.setup_car(CAR.VOLKSWAGEN_PASSAT_NMS)

    presses = []
    for state in (0, value, value, 0):
      can = [packer.make_can_msg("GRA_Neu", 0, {"GRA_Zeitluecke": state})]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])
      presses.append([(str(event.type), event.pressed) for event in CS.buttonEvents])

    assert presses == [[], [("gapAdjustCruise", True)], [], [("gapAdjustCruise", False)]]

  @pytest.mark.parametrize("status, temporary, permanent", [
    (0, False, True),  # disabled
    (1, False, False),  # initializing
    (4, True, False),  # rejected
  ])
  def test_steer_faults(self, status, temporary, permanent):
    CI, packer = self.setup_car(CAR.VOLKSWAGEN_GOLF_MK7)

    # The steering unit has started once
    for value in (3, status):
      can = [packer.make_can_msg("LH_EPS_03", 0, {"EPS_HCA_Status": value})]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.steerFaultTemporary == temporary
    assert CS.steerFaultPermanent == permanent


class TestVolkswagenPlatformConfigs:
  def test_spare_part_fw_pattern(self, subtests):
    # Relied on for determining if a FW is likely VW
    for platform, ecus in FW_VERSIONS.items():
      with subtests.test(platform=platform.value):
        for fws in ecus.values():
          for fw in fws:
            assert SPARE_PART_FW_PATTERN.match(fw) is not None, f"Bad FW: {fw}"

  def test_chassis_codes(self, subtests):
    for platform in CAR:
      with subtests.test(platform=platform.value):
        assert len(platform.config.wmis) > 0, "WMIs not set"
        assert len(platform.config.chassis_codes) > 0, "Chassis codes not set"
        assert all(CHASSIS_CODE_PATTERN.match(cc) for cc in \
                            platform.config.chassis_codes), "Bad chassis codes"

        # No two platforms should share chassis codes
        for comp in CAR:
          if platform == comp:
            continue
          assert set() == platform.config.chassis_codes & comp.config.chassis_codes, \
                           f"Shared chassis codes: {comp}"

  def test_custom_fuzzy_fingerprinting(self, subtests):
    all_radar_fw = list({fw for ecus in FW_VERSIONS.values() for fw in ecus[Ecu.fwdRadar, 0x757, None]})

    for platform in CAR:
      with subtests.test(platform=platform.name):
        for wmi in WMI:
          for chassis_code in platform.config.chassis_codes | {"00"}:
            vin = ["0"] * 17
            vin[0:3] = wmi
            vin[6:8] = chassis_code
            vin = "".join(vin)

            # Check a few FW cases - expected, unexpected
            for radar_fw in random.sample(all_radar_fw, 5) + [b'\xf1\x875Q0907572G \xf1\x890571', b'\xf1\x877H9907572AA\xf1\x890396']:
              should_match = ((wmi in platform.config.wmis and chassis_code in platform.config.chassis_codes) and
                              radar_fw in all_radar_fw)

              live_fws = {(0x757, None): [radar_fw]}
              matches = FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fws, vin, FW_VERSIONS)

              expected_matches = {platform} if should_match else set()
              assert expected_matches == matches, "Bad match"
