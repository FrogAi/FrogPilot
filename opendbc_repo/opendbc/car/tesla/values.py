import re
from dataclasses import dataclass, field
from enum import Enum, IntFlag
from opendbc.car import Bus, CarSpecs, DbcDict, PlatformConfig, Platforms
from opendbc.car.lateral import AngleSteeringLimitsVM
from opendbc.car.structs import CarParams, CarState
from opendbc.car.docs_definitions import CarDocs, CarFootnote, CarHarness, CarParts, Column
from opendbc.car.fw_query_definitions import FwQueryConfig, Request, StdQueries

Ecu = CarParams.Ecu


class Footnote(Enum):
  HW_TYPE = CarFootnote(
    "Model year 2019 can have HW2.5 or HW3, and model years 2023 and 2024 can have HW3 or HW4, depending on build date and factory. " +
    "To check which hardware type your vehicle has, look for " +
    "<b>Autopilot computer</b> under <b>Software -> Additional Vehicle Information</b> on your vehicle's touchscreen. </br></br>" +
    "See <a href=\"https://www.notateslaapp.com/news/2173/how-to-check-if-your-tesla-has-hardware-4-ai4-or-hardware-3\">this page</a> for more information.",
    Column.MODEL)

  SETUP = CarFootnote(
    "See more setup details for <a href=\"https://github.com/commaai/openpilot/wiki/tesla\" target=\"_blank\">Tesla</a>.",
    Column.MAKE, setup_note=True)


@dataclass
class TeslaCarDocsHW3(CarDocs):
  package: str = "All"
  car_parts: CarParts = field(default_factory=CarParts.common([CarHarness.tesla_a]))
  footnotes: list[Enum] = field(default_factory=lambda: [Footnote.HW_TYPE, Footnote.SETUP])


@dataclass
class TeslaCarDocsHW4(CarDocs):
  package: str = "All"
  car_parts: CarParts = field(default_factory=CarParts.common([CarHarness.tesla_b]))
  footnotes: list[Enum] = field(default_factory=lambda: [Footnote.HW_TYPE, Footnote.SETUP])


@dataclass
class TeslaPlatformConfig(PlatformConfig):
  dbc_dict: DbcDict = field(default_factory=lambda: {Bus.party: 'tesla_model3_party'})


class TeslaFlags(IntFlag):
  LONG_CONTROL = 1
  MISSING_DAS_SETTINGS = 4
  NO_SDM1 = 8  # HW1 without SDM1, the seatbelt is in RCM_status
  HW1 = 16  # Autopilot 1, with the messages in tesla_can

  # deprecated flags
  # old 2-bit FW is now dashcammed
  DAS_STEERING_3_BIT_DEPRECATED = 2


class CAR(Platforms):
  TESLA_MODEL_3 = TeslaPlatformConfig(
    [
      TeslaCarDocsHW3("Tesla Model 3 (with HW2.5) 2019"),
      TeslaCarDocsHW3("Tesla Model 3 (with HW3) 2019-23"),
      TeslaCarDocsHW4("Tesla Model 3 (with HW4) 2024-25"),
    ],
    CarSpecs(wheelbase=2.875, steerRatio=12.0),
    {Bus.party: 'tesla_model3_party', Bus.radar: 'tesla_radar_continental_generated'},
  )
  TESLA_MODEL_Y = TeslaPlatformConfig(
    [
      TeslaCarDocsHW3("Tesla Model Y (with HW3) 2020-24"),
      TeslaCarDocsHW4("Tesla Model Y (with HW4) 2023-25"),
    ],
    CarSpecs(wheelbase=2.890, steerRatio=12.0),
    {Bus.party: 'tesla_model3_party', Bus.radar: 'tesla_radar_continental_generated'},
  )
  TESLA_MODEL_X = TeslaPlatformConfig(
    [TeslaCarDocsHW4("Tesla Model X (with HW4) 2024")],
    CarSpecs(wheelbase=2.960, steerRatio=12.0),
  )
  # Connects at the forward camera: the car is on bus 0, the radar on bus 1, and the camera on bus 2
  TESLA_MODEL_S_HW1 = TeslaPlatformConfig(
    [CarDocs("Tesla Model S (with HW1) 2014-16", "All", car_parts=CarParts.common([CarHarness.custom]))],
    CarSpecs(wheelbase=2.960, steerRatio=14.0),
    {Bus.party: 'tesla_can', Bus.radar: 'tesla_radar_bosch_generated'},
    flags=TeslaFlags.HW1,
  )


# e.g. TeMYG4_Main_0.0.0 (92),E4H015.09.2 is a build, the model's letter, then the variant and its version
FW_PATTERN = re.compile(br"(?P<build>.+),(?P<model>[EYX])\d?[A-Z]*\d{3}\.\d+(?:\.\d+)?")

MODEL_TO_CAR = {
  b"E": CAR.TESLA_MODEL_3,
  b"X": CAR.TESLA_MODEL_X,
  b"Y": CAR.TESLA_MODEL_Y,
}


def get_platform_codes(fw_versions: list[bytes] | set[bytes]) -> set[tuple[bytes, bytes]]:
  codes = set()
  for fw in fw_versions:
    match = FW_PATTERN.fullmatch(fw)
    if match is not None:
      codes.add((match.group("build"), match.group("model")))

  return codes


def match_fw_to_car_fuzzy(live_fw_versions, vin, offline_fw_versions) -> set[str]:
  # An update can change what the messages mean, so its build has to be one that's already listed
  listed_builds = set()
  for ecus in offline_fw_versions.values():
    for fw_versions in ecus.values():
      listed_builds |= {build for build, _ in get_platform_codes(fw_versions)}

  candidates = set()
  for fw_versions in live_fw_versions.values():
    for build, model in get_platform_codes(fw_versions):
      if build in listed_builds:
        candidates.add(MODEL_TO_CAR[model])

  return {str(c) for c in candidates}


FW_QUERY_CONFIG = FwQueryConfig(
  # HW1 answers with its part number
  fw_version_regex=FW_PATTERN.pattern + br"|\d{7}-\d{2}-[0-9A-Z]{3}\x00{10}",
  requests=[
    Request(
      [StdQueries.TESTER_PRESENT_REQUEST, StdQueries.SUPPLIER_SOFTWARE_VERSION_REQUEST],
      [StdQueries.TESTER_PRESENT_RESPONSE, StdQueries.SUPPLIER_SOFTWARE_VERSION_RESPONSE],
      bus=0,
    ),
    # HW1
    Request(
      [StdQueries.TESTER_PRESENT_REQUEST, StdQueries.MANUFACTURER_SOFTWARE_VERSION_REQUEST],
      [StdQueries.TESTER_PRESENT_RESPONSE, StdQueries.MANUFACTURER_SOFTWARE_VERSION_RESPONSE],
      bus=0,
    ),
  ],
  match_fw_to_car_fuzzy=match_fw_to_car_fuzzy,
)


class CANBUS:
  party = 0
  vehicle = 1
  autopilot_party = 2


GEAR_MAP = {
  "DI_GEAR_INVALID": CarState.GearShifter.unknown,
  "DI_GEAR_P": CarState.GearShifter.park,
  "DI_GEAR_R": CarState.GearShifter.reverse,
  "DI_GEAR_N": CarState.GearShifter.neutral,
  "DI_GEAR_D": CarState.GearShifter.drive,
  "DI_GEAR_SNA": CarState.GearShifter.unknown,
}


class CarControllerParams:
  ANGLE_LIMITS: AngleSteeringLimitsVM = AngleSteeringLimitsVM(
    # EPAS faults above this angle
    360,  # deg
    # limit angle rate to both prevent a fault and for low speed comfort (~12 mph rate down to 0 mph)
    MAX_ANGLE_RATE=5,  # deg/20ms frame, EPS faults at 12 at a standstill
  )

  STEER_STEP = 2  # Angle command is sent at 50 Hz
  ACCEL_MAX = 2.0    # m/s^2
  ACCEL_MIN = -3.48  # m/s^2
  JERK_LIMIT_MAX = 4.9  # m/s^3, ACC faults at 5.0
  JERK_LIMIT_MIN = -4.9  # m/s^3, ACC faults at 5.0


class TeslaSafetyFlags(IntFlag):
  LONG_CONTROL = 1
  HW1 = 4

  # deprecated flags
  DAS_STEERING_3_BIT_DEPRECATED = 2


DBC = CAR.create_dbc_map()

STEER_THRESHOLD = 1
