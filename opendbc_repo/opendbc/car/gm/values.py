from dataclasses import dataclass, field
from enum import Enum, IntFlag

from opendbc.car import Bus, PlatformConfig, DbcDict, Platforms, CarSpecs
from opendbc.car.structs import CarParams
from opendbc.car.docs_definitions import CarDocs, CarFootnote, CarHarness, CarParts, Column, SupportType
from opendbc.car.fw_query_definitions import FwQueryConfig, Request, StdQueries


class CarControllerParams:
  STEER_MAX = 300  # GM limit is 3Nm. Used by carcontroller to generate LKA output
  STEER_STEP = 3  # Active control frames per command (~33hz)
  INACTIVE_STEER_STEP = 10  # Inactive control frames per command (10hz)
  STEER_DELTA_UP = 10  # Delta rates require review due to observed EPS weakness
  STEER_DELTA_DOWN = 15
  STEER_DRIVER_ALLOWANCE = 65
  STEER_DRIVER_MULTIPLIER = 4
  STEER_DRIVER_FACTOR = 100
  NEAR_STOP_BRAKE_PHASE = 0.5  # m/s

  # Heartbeat for dash "Service Adaptive Cruise" and "Service Front Camera"
  ADAS_KEEPALIVE_STEP = 100
  CAMERA_KEEPALIVE_STEP = 100

  # Allow small margin below -3.5 m/s^2 from ISO 15622:2018 since we
  # perform the closed loop control, and might need some
  # to apply some more braking if we're on a downhill slope.
  # Our controller should still keep the 2 second average above
  # -3.5 m/s^2 as per planner limits
  ACCEL_MAX = 2.  # m/s^2
  ACCEL_MIN = -4.  # m/s^2

  def __init__(self, CP):
    # Gas/brake lookups
    self.MAX_BRAKE = 400  # ~ -4.0 m/s^2 with regen

    if CP.carFingerprint in (CAMERA_ACC_CAR | SDGM_CAR):
      self.MAX_GAS = 1346.0
      self.MAX_ACC_REGEN = -540.0
      self.INACTIVE_REGEN = -500.0
      # Camera ACC vehicles have no regen while enabled.
      # Camera transitions to MAX_ACC_REGEN from zero gas and uses friction brakes instantly
      max_regen_acceleration = 0.

    else:
      self.MAX_GAS = 1018.0  # Safety limit, not ACC max. Stock ACC >2042 from standstill.
      self.MAX_ACC_REGEN = -650.0  # Max ACC regen is slightly less than max paddle regen
      self.INACTIVE_REGEN = -650.0
      # ICE has much less engine braking force compared to regen in EVs,
      # lower threshold removes some braking deadzone
      max_regen_acceleration = -1. if CP.carFingerprint in EV_CAR else -0.1

    self.GAS_LOOKUP_BP = [max_regen_acceleration, 0., self.ACCEL_MAX]
    self.GAS_LOOKUP_V = [self.MAX_ACC_REGEN, 0., self.MAX_GAS]

    self.BRAKE_LOOKUP_BP = [self.ACCEL_MIN, max_regen_acceleration]
    self.BRAKE_LOOKUP_V = [self.MAX_BRAKE, 0.]


class GMSafetyFlags(IntFlag):
  HW_CAM = 1
  HW_CAM_LONG = 2
  EV = 4
  NO_ACCELERATOR_POS = 256

  # OPGM variables
  GAS_INTERCEPTOR = 8
  HW_ASCM_LONG = 16
  NO_ACC = 32
  NO_ACC_PCM_CRUISE = 64


class GMFlags(IntFlag):
  # Detected flags
  HAS_BSM = 1  # blind spot monitoring

  # OPGM variables
  CC_LONG = 2
  HAS_PEDAL = 4
  NO_CAMERA = 8
  PEDAL_LONG = 16

  # FrogPilot variables
  SNG = 32
  USE_PITCH = 64


class Footnote(Enum):
  SETUP = CarFootnote(
    "See more setup details for <a href=\"https://github.com/commaai/openpilot/wiki/gm\" target=\"_blank\">GM</a>.",
    Column.MAKE, setup_note=True)

  # OPGM variables
  NO_ACC = CarFootnote(
    "This car has regular cruise control, not ACC, so it does not slow down for traffic by itself. openpilot turns on when you set cruise control while " +
    "driving 24 mph or faster. When you brake or cruise control turns off, openpilot turns off too, steering included. With openpilot Longitudinal Control " +
    "(Alpha) off or not available, openpilot only steers, so you have to slow down yourself. With it on, openpilot also changes your cruise speed to follow " +
    "the car ahead and to start slowing for curves, red lights, and stop signs. It can miss any of them, including the car ahead. It cannot stop this car or " +
    "slow it quickly, and it turns off at around 24 mph, even while it is slowing for a red light. You still have to brake for red lights, stop signs, sharp " +
    "curves, and traffic that slows quickly or stops. A Chevrolet Bolt with a comma pedal, an add-on part for the accelerator, works differently. There, " +
    "openpilot controls your speed and can slow to a stop, but it can miss the same things. It cannot use the brakes, so you still have to brake whenever it " +
    "does not slow in time. Always be ready to steer and brake.",
    Column.LONGITUDINAL)


@dataclass
class GMCarDocs(CarDocs):
  package: str = "Adaptive Cruise Control (ACC)"

  def init_make(self, CP: CarParams):
    if CP.networkLocation == CarParams.NetworkLocation.fwdCamera:
      if CP.carFingerprint in SDGM_CAR:
        self.car_parts = CarParts.common([CarHarness.gmsdgm])
      else:
        self.car_parts = CarParts.common([CarHarness.gm])
    else:
      self.footnotes.insert(0, Footnote.SETUP)
      self.car_parts = CarParts.common([CarHarness.obd_ii])

  # OPGM variables
  def init(self, CP: CarParams, all_footnotes: dict[Enum, int] | None = None):
    if CP.carFingerprint in CC_ONLY_CAR:
      self.footnotes.append(Footnote.NO_ACC)
      self.support_link = "#community"
      self.support_type = SupportType.COMMUNITY

    super().init(CP, all_footnotes)

    if CP.carFingerprint in CC_ONLY_CAR:
      # comma's shop doesn't list these cars, so the link names their harness
      self.row[Column.HARDWARE] = str(self.row[Column.HARDWARE]).replace(f"harness={self.name}", "harness=GM")

      if not CP.alphaLongitudinalAvailable:
        self.row[Column.LONGITUDINAL] = "None"

    return self


@dataclass(frozen=True, kw_only=True)
class GMCarSpecs(CarSpecs):
  tireStiffnessFactor: float = 0.444  # not optimized yet


@dataclass
class GMPlatformConfig(PlatformConfig):
  dbc_dict: DbcDict = field(default_factory=lambda: {
    Bus.pt: 'gm_global_a_powertrain_generated',
    Bus.radar: 'gm_global_a_object',
    Bus.chassis: 'gm_global_a_chassis',
  })


@dataclass
class GMASCMPlatformConfig(GMPlatformConfig):
  def init(self):
    # ASCM is supported, but due to a janky install and hardware configuration, we are not showing in the car docs
    self.car_docs = []


@dataclass
class GMSDGMPlatformConfig(GMPlatformConfig):
  def init(self):
    # Don't show in docs until the harness is sold. See https://github.com/commaai/openpilot/issues/32471
    self.car_docs = []


class CAR(Platforms):
  HOLDEN_ASTRA = GMASCMPlatformConfig(
    [GMCarDocs("Holden Astra 2017")],
    GMCarSpecs(wheelbase=2.662, steerRatio=15.7, centerToFrontRatio=0.4),
  )
  CHEVROLET_VOLT = GMASCMPlatformConfig(
    [GMCarDocs("Chevrolet Volt 2017-18", min_enable_speed=0, video="https://youtu.be/QeMCN_4TFfQ")],
    GMCarSpecs(wheelbase=2.69, steerRatio=17.7, centerToFrontRatio=0.45, tireStiffnessFactor=0.469),
  )
  CADILLAC_ATS = GMASCMPlatformConfig(
    [GMCarDocs("Cadillac ATS Premium Performance 2018")],
    GMCarSpecs(wheelbase=2.78, steerRatio=15.3),
  )
  CHEVROLET_MALIBU = GMASCMPlatformConfig(
    [GMCarDocs("Chevrolet Malibu Premier 2017")],
    GMCarSpecs(wheelbase=2.83, steerRatio=15.8, centerToFrontRatio=0.4),
  )
  GMC_ACADIA = GMASCMPlatformConfig(
    [GMCarDocs("GMC Acadia 2018", video="https://www.youtube.com/watch?v=0ZN6DdsBUZo")],
    GMCarSpecs(wheelbase=2.86, steerRatio=14.4, centerToFrontRatio=0.4),
  )
  BUICK_LACROSSE = GMASCMPlatformConfig(
    [GMCarDocs("Buick LaCrosse 2017-19", "Driver Confidence Package 2")],
    GMCarSpecs(wheelbase=2.91, steerRatio=15.8, centerToFrontRatio=0.4),
  )
  BUICK_REGAL = GMASCMPlatformConfig(
    [GMCarDocs("Buick Regal Essence 2018")],
    GMCarSpecs(wheelbase=2.83, steerRatio=14.4, centerToFrontRatio=0.4),
  )
  CADILLAC_ESCALADE = GMASCMPlatformConfig(
    [GMCarDocs("Cadillac Escalade 2017", "Driver Assist Package")],
    GMCarSpecs(wheelbase=2.95, steerRatio=17.3),
  )
  CADILLAC_ESCALADE_ESV = GMASCMPlatformConfig(
    [GMCarDocs("Cadillac Escalade ESV 2016", "Adaptive Cruise Control (ACC) & LKAS")],
    GMCarSpecs(wheelbase=3.302, steerRatio=17.3, tireStiffnessFactor=1.0),
  )
  CADILLAC_ESCALADE_ESV_2016_CAD = GMASCMPlatformConfig(
    [GMCarDocs("Cadillac Escalade ESV (Canada only) 2016", "Adaptive Cruise Control (ACC) & LKAS")],
    CADILLAC_ESCALADE_ESV.specs,
  )
  CADILLAC_ESCALADE_ESV_2019 = GMASCMPlatformConfig(
    [GMCarDocs("Cadillac Escalade ESV 2019", "Adaptive Cruise Control (ACC) & LKAS")],
    CADILLAC_ESCALADE_ESV.specs,
  )
  CHEVROLET_BOLT_EUV = GMPlatformConfig(
    [
      GMCarDocs("Chevrolet Bolt EUV 2022-23", "Premier or Premier Redline Trim, without Super Cruise Package", video="https://youtu.be/xvwzGMUA210"),
      GMCarDocs("Chevrolet Bolt EV 2022-23", "2LT Trim with Adaptive Cruise Control Package"),
    ],
    GMCarSpecs(wheelbase=2.63779, steerRatio=16.8, centerToFrontRatio=0.4, tireStiffnessFactor=1.0),
  )
  CHEVROLET_SILVERADO = GMPlatformConfig(
    [
      GMCarDocs("Chevrolet Silverado 1500 2020-21", "Safety Package II"),
      GMCarDocs("GMC Sierra 1500 2020-21", "Driver Alert Package II", video="https://youtu.be/5HbNoBLzRwE"),
    ],
    GMCarSpecs(wheelbase=3.75, steerRatio=16.3, tireStiffnessFactor=1.0),
  )
  CHEVROLET_EQUINOX = GMPlatformConfig(
    [GMCarDocs("Chevrolet Equinox 2019-24")],
    GMCarSpecs(wheelbase=2.72, steerRatio=14.4, centerToFrontRatio=0.4),
  )
  CHEVROLET_TRAILBLAZER = GMPlatformConfig(
    [GMCarDocs("Chevrolet Trailblazer 2021-22")],
    GMCarSpecs(wheelbase=2.64, steerRatio=16.8, centerToFrontRatio=0.4, tireStiffnessFactor=1.0),
  )
  CADILLAC_XT4 = GMSDGMPlatformConfig(
    [GMCarDocs("Cadillac XT4 2023", "Driver Assist Package")],
    GMCarSpecs(wheelbase=2.78, steerRatio=16.19, centerToFrontRatio=0.4, tireStiffnessFactor=0.5),
  )
  CHEVROLET_VOLT_2019 = GMSDGMPlatformConfig(
    [GMCarDocs("Chevrolet Volt 2019", "Adaptive Cruise Control (ACC) & LKAS")],
    GMCarSpecs(wheelbase=2.69, steerRatio=15.7, centerToFrontRatio=0.45),
  )
  CHEVROLET_TRAVERSE = GMSDGMPlatformConfig(
    [GMCarDocs("Chevrolet Traverse 2022-23", "RS, Premier, or High Country Trim")],
    GMCarSpecs(wheelbase=3.07, steerRatio=17.9, centerToFrontRatio=0.4),
  )
  GMC_YUKON = GMPlatformConfig(
    [GMCarDocs("GMC Yukon 2019-20", "Adaptive Cruise Control (ACC) & LKAS")],
    GMCarSpecs(wheelbase=2.946, steerRatio=17.3, centerToFrontRatio=0.5),
  )
  CHEVROLET_VOLT_ASCM = GMASCMPlatformConfig(
    [GMCarDocs("Chevrolet Volt 2017-18")],
    CHEVROLET_VOLT.specs,
  )

  # OPGM variables
  CADILLAC_CT6_CC = GMPlatformConfig(
    [GMCarDocs("Cadillac CT6 No ACC 2017", "Lane Keep Assist (LKA)")],
    GMCarSpecs(wheelbase=3.109, steerRatio=16.3, centerToFrontRatio=0.48),
  )
  CADILLAC_XT5_CC = GMPlatformConfig(
    [GMCarDocs("Cadillac XT5 No ACC 2017", "Lane Keep Assist (LKA)")],
    GMCarSpecs(wheelbase=2.8575, steerRatio=16.34, centerToFrontRatio=0.4),
  )
  CHEVROLET_BOLT_2017 = GMPlatformConfig(
    [GMCarDocs("Chevrolet Bolt EV No ACC 2017", "Lane Keep Assist (LKA)")],
    GMCarSpecs(wheelbase=2.601, steerRatio=16.8, centerToFrontRatio=0.44, tireStiffnessFactor=0.5),
  )
  CHEVROLET_BOLT_2018 = GMPlatformConfig(
    [GMCarDocs("Chevrolet Bolt EV No ACC 2018-21", "Lane Keep Assist (LKA)")],
    CHEVROLET_BOLT_2017.specs,
  )
  CHEVROLET_BOLT_CC = GMPlatformConfig(
    [
      GMCarDocs("Chevrolet Bolt EUV No ACC 2022-23", "Lane Keep Assist (LKA)"),
      GMCarDocs("Chevrolet Bolt EV No ACC 2022-23", "Lane Keep Assist (LKA)"),
    ],
    GMCarSpecs(wheelbase=2.638, steerRatio=16.8, centerToFrontRatio=0.44, tireStiffnessFactor=0.5),
  )
  CHEVROLET_BOLT_EUV_MODIFIED = CHEVROLET_BOLT_EUV.override(
    car_docs=[],
    specs=GMCarSpecs(wheelbase=2.638, steerRatio=16.8, centerToFrontRatio=0.44, tireStiffnessFactor=0.47),
  )
  CHEVROLET_EQUINOX_CC = GMPlatformConfig(
    [GMCarDocs("Chevrolet Equinox No ACC 2019-22", "Lane Keep Assist (LKA)")],
    GMCarSpecs(wheelbase=2.725, steerRatio=16.8, centerToFrontRatio=0.42, tireStiffnessFactor=0.5),
  )
  CHEVROLET_EQUINOX_MODIFIED = CHEVROLET_EQUINOX.override(car_docs=[], specs=CHEVROLET_EQUINOX_CC.specs)
  CHEVROLET_MALIBU_CC = GMPlatformConfig(
    [GMCarDocs("Chevrolet Malibu No ACC 2023", "Lane Keep Assist (LKA)")],
    CHEVROLET_MALIBU.specs,
  )
  CHEVROLET_SILVERADO_MODIFIED = CHEVROLET_SILVERADO.override(
    car_docs=[],
    specs=GMCarSpecs(wheelbase=3.745, steerRatio=16.3, centerToFrontRatio=0.41, tireStiffnessFactor=0.42),
  )
  CHEVROLET_SUBURBAN_CC = GMPlatformConfig(
    [
      GMCarDocs("Chevrolet Suburban No ACC 2016-20", "Lane Keep Assist (LKA)"),
      GMCarDocs("GMC Yukon No ACC 2016-20", "Lane Keep Assist (LKA)"),
    ],
    GMCarSpecs(wheelbase=3.124, steerRatio=17.3, centerToFrontRatio=0.49),
  )
  CHEVROLET_TRAILBLAZER_CC = GMPlatformConfig(
    [GMCarDocs("Chevrolet Trailblazer No ACC 2024", "Lane Keep Assist (LKA)")],
    GMCarSpecs(wheelbase=2.639, steerRatio=16.8, centerToFrontRatio=0.39, tireStiffnessFactor=0.5),
  )
  CHEVROLET_TRAILBLAZER_MODIFIED = CHEVROLET_TRAILBLAZER.override(car_docs=[], specs=CHEVROLET_TRAILBLAZER_CC.specs)
  CHEVROLET_VOLT_MODIFIED = CHEVROLET_VOLT.override(
    dbc_dict=CHEVROLET_VOLT.dbc_dict | {Bus.pt: "gm_global_a_powertrain_volt_generated"},
    specs=GMCarSpecs(wheelbase=2.694, steerRatio=17.7, centerToFrontRatio=0.4, tireStiffnessFactor=0.75),
  )

  # FrogPilot variables
  BUICK_BABYENCLAVE = GMSDGMPlatformConfig(
    [GMCarDocs("Buick Baby Enclave 2020-23")],
    GMCarSpecs(wheelbase=2.863, steerRatio=16.0),
  )
  CADILLAC_XT4_MODIFIED = CADILLAC_XT4.override()
  CHEVROLET_TRAX = GMPlatformConfig(
    [GMCarDocs("Chevrolet Trax 2024")],
    GMCarSpecs(wheelbase=2.7, steerRatio=16.4, centerToFrontRatio=0.39, tireStiffnessFactor=0.7),
  )
  CHEVROLET_TRAX_MODIFIED = CHEVROLET_TRAX.override(car_docs=[])
  CHEVROLET_VOLT_CC = GMPlatformConfig(
    [GMCarDocs("Chevrolet Volt No ACC 2016-18", "Lane Keep Assist (LKA)")],
    CHEVROLET_VOLT_MODIFIED.specs,
  )


class CruiseButtons:
  INIT = 0
  UNPRESS = 1
  RES_ACCEL = 2
  DECEL_SET = 3
  MAIN = 5
  CANCEL = 6


class AccState:
  OFF = 0
  ACTIVE = 1
  FAULTED = 3
  STANDSTILL = 4


class CanBus:
  POWERTRAIN = 0
  OBSTACLE = 1
  CAMERA = 2
  CHASSIS = 2
  LOOPBACK = 128
  DROPPED = 192


# In a Data Module, an identifier is a string used to recognize an object,
# either by itself or together with the identifiers of parent objects.
# Each returns a 4 byte hex representation of the decimal part number. `b"\x02\x8c\xf0'"` -> 42790951
GM_BOOT_SOFTWARE_PART_NUMER_REQUEST = b'\x1a\xc0'  # likely does not contain anything useful
GM_SOFTWARE_MODULE_1_REQUEST = b'\x1a\xc1'
GM_SOFTWARE_MODULE_2_REQUEST = b'\x1a\xc2'
GM_SOFTWARE_MODULE_3_REQUEST = b'\x1a\xc3'

# Part number of XML data file that is used to configure ECU
GM_XML_DATA_FILE_PART_NUMBER = b'\x1a\x9c'
GM_XML_CONFIG_COMPAT_ID = b'\x1a\x9b'  # used to know if XML file is compatible with the ECU software/hardware

# This DID is for identifying the part number that reflects the mix of hardware,
# software, and calibrations in the ECU when it first arrives at the vehicle assembly plant.
# If there's an Alpha Code, it's associated with this part number and stored in the DID $DB.
GM_END_MODEL_PART_NUMBER_REQUEST = b'\x1a\xcb'
GM_END_MODEL_PART_NUMBER_ALPHA_CODE_REQUEST = b'\x1a\xdb'
GM_BASE_MODEL_PART_NUMBER_REQUEST = b'\x1a\xcc'
GM_BASE_MODEL_PART_NUMBER_ALPHA_CODE_REQUEST = b'\x1a\xdc'
GM_FW_RESPONSE = b'\x5a'

GM_FW_REQUESTS = [
  GM_BOOT_SOFTWARE_PART_NUMER_REQUEST,
  GM_SOFTWARE_MODULE_1_REQUEST,
  GM_SOFTWARE_MODULE_2_REQUEST,
  GM_SOFTWARE_MODULE_3_REQUEST,
  GM_XML_DATA_FILE_PART_NUMBER,
  GM_XML_CONFIG_COMPAT_ID,
  GM_END_MODEL_PART_NUMBER_REQUEST,
  GM_END_MODEL_PART_NUMBER_ALPHA_CODE_REQUEST,
  GM_BASE_MODEL_PART_NUMBER_REQUEST,
  GM_BASE_MODEL_PART_NUMBER_ALPHA_CODE_REQUEST,
]

GM_RX_OFFSET = 0x400

FW_REQUESTS_USED_FOR_FINGERPRINTING = [
  GM_SOFTWARE_MODULE_1_REQUEST
]

FW_QUERY_CONFIG = FwQueryConfig(
  fw_version_regex=br"[\x00-\xff]+",
  requests=[request for req in GM_FW_REQUESTS for request in [
    Request(
      [StdQueries.SHORT_TESTER_PRESENT_REQUEST, req],
      [StdQueries.SHORT_TESTER_PRESENT_RESPONSE, GM_FW_RESPONSE + bytes([req[-1]])],
      rx_offset=GM_RX_OFFSET,
      bus=0,
      logging=req not in FW_REQUESTS_USED_FOR_FINGERPRINTING,
    ),
  ]],
)

# TODO: detect most of these sets live
EV_CAR = {CAR.CHEVROLET_VOLT, CAR.CHEVROLET_VOLT_2019, CAR.CHEVROLET_BOLT_EUV, CAR.CHEVROLET_VOLT_ASCM, CAR.CHEVROLET_VOLT_CC}

# We're integrated at the camera with VOACC on these cars (instead of ASCM w/ OBD-II harness)
CAMERA_ACC_CAR = {CAR.CHEVROLET_BOLT_EUV, CAR.CHEVROLET_SILVERADO, CAR.CHEVROLET_EQUINOX, CAR.CHEVROLET_TRAILBLAZER, CAR.CHEVROLET_TRAX, CAR.GMC_YUKON}

# Alt ASCMActiveCruiseControlStatus
ALT_ACCS = {CAR.GMC_YUKON}

# We're integrated at the Safety Data Gateway Module on these cars
SDGM_CAR = {CAR.BUICK_BABYENCLAVE, CAR.CADILLAC_XT4, CAR.CADILLAC_XT4_MODIFIED, CAR.CHEVROLET_VOLT_2019, CAR.CHEVROLET_TRAVERSE}

# We're integrated at the ASCM on these cars, which keeps running ACC (instead of being replaced w/ OBD-II harness)
ASCM_INT = {CAR.CHEVROLET_VOLT_ASCM}

# OPGM variables
CC_LONG_CAR = {CAR.CHEVROLET_BOLT_2017, CAR.CHEVROLET_BOLT_2018, CAR.CHEVROLET_BOLT_CC}
CC_ONLY_CAR = {CAR.CADILLAC_CT6_CC, CAR.CADILLAC_XT5_CC, CAR.CHEVROLET_BOLT_2017, CAR.CHEVROLET_BOLT_2018, CAR.CHEVROLET_BOLT_CC, CAR.CHEVROLET_EQUINOX_CC,
               CAR.CHEVROLET_MALIBU_CC, CAR.CHEVROLET_SUBURBAN_CC, CAR.CHEVROLET_TRAILBLAZER_CC, CAR.CHEVROLET_VOLT_CC}
NO_CAMERA_CAR: set[CAR] = set()
PEDAL_CAR = {CAR.CHEVROLET_BOLT_2017, CAR.CHEVROLET_BOLT_2018, CAR.CHEVROLET_BOLT_CC}
PEDAL_HELD_CAR = {CAR.CHEVROLET_BOLT_EUV, CAR.CHEVROLET_EQUINOX, CAR.CHEVROLET_SILVERADO, CAR.CHEVROLET_TRAILBLAZER, CAR.CHEVROLET_VOLT}

# comma's names mean stock hardware, so a modified car with ACC, such as one with a comma pedal, goes by another name
MODIFIED_CARS = {
  CAR.CHEVROLET_BOLT_EUV: CAR.CHEVROLET_BOLT_EUV_MODIFIED,
  CAR.CHEVROLET_EQUINOX: CAR.CHEVROLET_EQUINOX_MODIFIED,
  CAR.CHEVROLET_SILVERADO: CAR.CHEVROLET_SILVERADO_MODIFIED,
  CAR.CHEVROLET_TRAILBLAZER: CAR.CHEVROLET_TRAILBLAZER_MODIFIED,
  CAR.CHEVROLET_VOLT: CAR.CHEVROLET_VOLT_MODIFIED,
}
STOCK_CARS = {modified: stock for stock, modified in MODIFIED_CARS.items()}

# FrogPilot variables
# Only cars whose real drives show their own distance menu moving ACCGapLevel, and their modified versions
DISTANCE_MENU_CAR = {CAR.CHEVROLET_BOLT_EUV, CAR.CHEVROLET_BOLT_EUV_MODIFIED, CAR.CHEVROLET_EQUINOX, CAR.CHEVROLET_EQUINOX_MODIFIED, CAR.CHEVROLET_SILVERADO,
                     CAR.CHEVROLET_SILVERADO_MODIFIED, CAR.CHEVROLET_TRAILBLAZER, CAR.CHEVROLET_TRAILBLAZER_MODIFIED}

STEER_THRESHOLD = 1.0

# OPGM variables
# The hardest a no-ACC car slows by itself
CRUISE_ACCEL_MIN = -0.9      # m/s^2, a Bolt with its own cruise in L
GAS_CRUISE_ACCEL_MIN = -0.3  # m/s^2, gas cars slow by 0.2 to 0.4, and counting on less than 0.3 only added crashes in simulation
PEDAL_ACCEL_MIN = -2.        # m/s^2, the middle of the 1.5 to 2.5 of a Bolt's full regen in L or one-pedal driving, by speed and car

PEDAL_MAX = 0.65  # the panda blocks a pedal command over 0.66

DBC = CAR.create_dbc_map()

# OPGM variables
# The Volt with a pedal keeps the ASCM Volt's gas and regen limits, the same ones its panda mode allows
CAMERA_ACC_CAR.update((CC_ONLY_CAR | set(MODIFIED_CARS.values())) - {CAR.CHEVROLET_VOLT_MODIFIED})
EV_CAR.update({CAR.CHEVROLET_BOLT_2017, CAR.CHEVROLET_BOLT_2018, CAR.CHEVROLET_BOLT_CC, CAR.CHEVROLET_BOLT_EUV_MODIFIED, CAR.CHEVROLET_VOLT_MODIFIED})

# FrogPilot variables
CAMERA_ACC_CAR.add(CAR.CHEVROLET_TRAX_MODIFIED)
MODIFIED_CARS[CAR.CADILLAC_XT4] = CAR.CADILLAC_XT4_MODIFIED
MODIFIED_CARS[CAR.CHEVROLET_TRAX] = CAR.CHEVROLET_TRAX_MODIFIED
PEDAL_HELD_CAR.add(CAR.CHEVROLET_TRAX)
STOCK_CARS[CAR.CADILLAC_XT4_MODIFIED] = CAR.CADILLAC_XT4
STOCK_CARS[CAR.CHEVROLET_TRAX_MODIFIED] = CAR.CHEVROLET_TRAX

# No drive shows how hard a Volt's own cruise slows it, so openpilot counts on no more than from a gas car's
GENTLE_CRUISE_CAR = (CC_ONLY_CAR - EV_CAR) | {CAR.CHEVROLET_VOLT_CC}
