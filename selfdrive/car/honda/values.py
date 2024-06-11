from dataclasses import dataclass, field
from enum import Enum, IntFlag

from cereal import car
from openpilot.common.conversions import Conversions as CV
from panda.python import uds
from openpilot.selfdrive.car import CarSpecs, DbcDict, PlatformConfig, Platforms, dbc_dict
from openpilot.selfdrive.car.docs_definitions import CarFootnote, CarHarness, CarDocs, CarParts, Column, CommonFootnote, Device
from openpilot.selfdrive.car.fw_query_definitions import FwQueryConfig, Request, StdQueries, p16

Ecu = car.CarParams.Ecu
VisualAlert = car.CarControl.HUDControl.VisualAlert


class CarControllerParams:
  # Allow small margin below -3.5 m/s^2 from ISO 15622:2018 since we
  # perform the closed loop control, and might need some
  # to apply some more braking if we're on a downhill slope.
  # Our controller should still keep the 2 second average above
  # -3.5 m/s^2 as per planner limits
  NIDEC_ACCEL_MIN = -4.0  # m/s^2
  NIDEC_ACCEL_MAX = 1.6  # m/s^2, lower than 2.0 m/s^2 for tuning reasons

  NIDEC_ACCEL_LOOKUP_BP = [-1., 0., .6]
  NIDEC_ACCEL_LOOKUP_V = [-4.8, 0., 2.0]

  NIDEC_MAX_ACCEL_V = [0.5, 2.4, 1.4, 0.6]
  NIDEC_MAX_ACCEL_BP = [0.0, 4.0, 10., 20.]

  NIDEC_GAS_MAX = 198  # 0xc6
  NIDEC_BRAKE_MAX = 1024 // 4

  BOSCH_ACCEL_MIN = -3.5  # m/s^2
  BOSCH_ACCEL_MAX = 2.0  # m/s^2

  BOSCH_GAS_LOOKUP_BP = [-0.2, 2.0]  # 2m/s^2
  BOSCH_GAS_LOOKUP_V = [0, 1600]
  # Optional coast lookup, blended in over BOSCH_COAST_SPEED_BP (see carcontroller). Empty = not used.
  BOSCH_COAST_GAS_LOOKUP_BP: list[float] = []
  BOSCH_COAST_GAS_LOOKUP_V: list[float] = []
  BOSCH_COAST_SPEED_BP = [4.0, 6.0]  # m/s: default lookup below, coast lookup above
  BOSCH_COAST_BRAKE_HYST = 0.05  # m/s^2: once braking, release 0.05 above the brake point (scaled with the blend)
  BOSCH_STOP_ACCEL = 0.0  # m/s^2: weaker brake requests are firmed up to this near a stop (see carcontroller). 0 = not used.

  STEER_STEP = 1  # 100 Hz
  STEER_DELTA_UP = 3  # min/max in 0.33s for all Honda
  STEER_DELTA_DOWN = 3
  STEER_GLOBAL_MIN_SPEED = 3 * CV.MPH_TO_MS

  # FrogPilot variables
  PEDAL_FACTOR_BP = [0., 5., 10.]  # m/s

  def __init__(self, CP):
    self.STEER_MAX = CP.lateralParams.torqueBP[-1]
    # mirror of list (assuming first item is zero) for interp of signed request values
    assert(CP.lateralParams.torqueBP[0] == 0)
    assert(CP.lateralParams.torqueBP[0] == 0)
    self.STEER_LOOKUP_BP = [v * -1 for v in CP.lateralParams.torqueBP][1:][::-1] + list(CP.lateralParams.torqueBP)
    self.STEER_LOOKUP_V = [v * -1 for v in CP.lateralParams.torqueV][1:][::-1] + list(CP.lateralParams.torqueV)

    if CP.carFingerprint in (CAR.ACURA_RDX_3G_MMR, CAR.ACURA_RDX_3G_MMR_MODIFIED, CAR.HONDA_ODYSSEY_5G_MMR, CAR.HONDA_ODYSSEY_5G_MMR_MODIFIED):
      self.BOSCH_GAS_LOOKUP_V = [0, 2000]
    elif CP.carFingerprint in (CAR.HONDA_CIVIC_BOSCH, CAR.HONDA_CIVIC_BOSCH_MODIFIED):
      self.BOSCH_GAS_LOOKUP_V = [0, 750]

    if (CP.carFingerprint == CAR.HONDA_ACCORD or
        (CP.carFingerprint == CAR.HONDA_ACCORD_MODIFIED and CP.flags & HondaFlags.MODIFIED_EPS)) and CP.flags & HondaFlags.HYBRID:
      # With no gas this car already slows about -0.4 to -0.5 m/s^2 (regen), so above ~13 mph taper the gas
      # down to zero at -0.45 instead of braking (and lighting the brake lights) for any request below -0.2.
      # The brake point must stay above openpilot's A_CRUISE_MIN (longitudinal_planner.py, -0.5 since
      # openpilot #39060): cruise never asks for less than that when over set speed, so it could never brake.
      # Above 0 m/s^2 this matches the default lookup. Below ~9 mph the default lookup is used, so weak
      # requests near a stop keep a brake request instead of adding gas.
      self.BOSCH_COAST_GAS_LOOKUP_BP = [-0.45, -0.2, 0.0, 2.0]
      self.BOSCH_COAST_GAS_LOOKUP_V = [0, 40, self.BOSCH_GAS_LOOKUP_V[1] * 0.2 / 2.2, self.BOSCH_GAS_LOOKUP_V[1]]

      # At walking pace this car ignores requests weaker than about -0.75, so it would creep and never stop
      self.BOSCH_STOP_ACCEL = -1.0

    # FrogPilot variables
    if CP.carFingerprint in (CAR.HONDA_CIVIC_MODIFIED, CAR.HONDA_PILOT_MODIFIED, CAR.HONDA_RIDGELINE_MODIFIED):
      self.PEDAL_FACTOR_V = [0.4, 0.6, 1.0]  # these cars' drives showed comma's line to be too strong
    else:
      self.PEDAL_FACTOR_V = [0.4, 0.7, 1.0]


class HondaFlags(IntFlag):
  # Detected flags
  # Bosch models with alternate set of LKAS_HUD messages
  BOSCH_EXT_HUD = 1
  BOSCH_ALT_BRAKE = 2
  HYBRID_ALT_BRAKEHOLD = 32768  # Some Nidec hybrids use a different brake hold message
  NIDEC_HYBRID = 65536  # Brake request in the hybrid signals

  # Static flags
  BOSCH = 4
  BOSCH_RADARLESS = 8

  NIDEC = 16
  NIDEC_ALT_PCM_ACCEL = 32
  NIDEC_ALT_SCM_MESSAGES = 64

  BOSCH_CANFD = 256

  HAS_ALL_DOOR_STATES = 8192  # Some Hondas have all door states, others only driver door
  BOSCH_ALT_RADAR = 512
  ALLOW_MANUAL_TRANS = 1024
  HYBRID = 2048
  SCM_CAR_STATE = 4096  # Parking brake in the SCM messages, gear in GEARBOX_AUTO or GEARBOX_CVT

  # FrogPilot variables
  HAS_PEDAL = 16384
  MODIFIED_EPS = 131072
  NIDEC_BRAKE_TUNE = 262144


# Car button codes
class CruiseButtons:
  RES_ACCEL = 4
  DECEL_SET = 3
  CANCEL = 2
  MAIN = 1


class CruiseSettings:
  DISTANCE = 3
  LKAS = 1


# See dbc files for info on values
VISUAL_HUD = {
  VisualAlert.none: 0,
  VisualAlert.fcw: 1,
  VisualAlert.steerRequired: 1,
  VisualAlert.ldw: 1,
  VisualAlert.brakePressed: 10,
  VisualAlert.wrongGear: 6,
  VisualAlert.seatbeltUnbuckled: 5,
  VisualAlert.speedTooHigh: 8
}


@dataclass
class HondaCarDocs(CarDocs):
  package: str = "Honda Sensing"

  def init_make(self, CP: car.CarParams):
    if CP.flags & HondaFlags.BOSCH:
      if CP.flags & HondaFlags.BOSCH_CANFD:
        harness = CarHarness.bosch_c
        self.footnotes.append(CommonFootnote.CANFD)
      elif CP.flags & HondaFlags.BOSCH_RADARLESS:
        harness = CarHarness.bosch_b
      else:
        harness = CarHarness.bosch_a
    else:
      harness = CarHarness.nidec

    if CP.carFingerprint in (CAR.HONDA_PILOT_4G,):
      self.car_parts = CarParts([Device.threex_angled_mount, harness])
    else:
      self.car_parts = CarParts.common([harness])


class Footnote(Enum):
  CIVIC_DIESEL = CarFootnote(
    "Manual transmission models are supported above 25mph. 2019 Honda Civic 1.6L Diesel Sedan does not have ALC below 12mph.",
    Column.FSR_STEERING)
  MANUAL_MINSPEED = CarFootnote(
    "Manual transmission models are supported above 25mph.",
    Column.MODEL)


@dataclass
class HondaBoschPlatformConfig(PlatformConfig):
  def init(self):
    self.flags |= HondaFlags.BOSCH


@dataclass
class HondaBoschCANFDPlatformConfig(HondaBoschPlatformConfig):
  dbc_dict: DbcDict = field(default_factory=lambda: dbc_dict('honda_common_canfd_generated', None))

  def init(self):
    super().init()
    self.flags |= HondaFlags.BOSCH_CANFD | HondaFlags.SCM_CAR_STATE


@dataclass
class HondaNidecPlatformConfig(PlatformConfig):
  def init(self):
    self.flags |= HondaFlags.NIDEC


# Certain Hondas have an extra steering sensor at the bottom of the steering rack,
# which improves controls quality as it removes the steering column torsion from feedback.
# Tire stiffness factor fictitiously lower if it includes the steering column torsion effect.
# For modeling details, see p.198-200 in "The Science of Vehicle Dynamics (2014), M. Guiggiani"


class CAR(Platforms):
  # Bosch Cars
  HONDA_NBOX_2G = HondaBoschPlatformConfig(
    [
      HondaCarDocs("Honda N-Box 2018", "All", min_steer_speed=5.),
    ],
    CarSpecs(mass=890., wheelbase=2.520, steerRatio=18.64),
    dbc_dict('honda_nbox_2018_can_generated', None),
    flags=HondaFlags.SCM_CAR_STATE,
  )
  HONDA_NVAN = HondaBoschPlatformConfig(
    [
      HondaCarDocs("Honda N-VAN 2018", "All", min_steer_speed=5.),
    ],
    CarSpecs(mass=950., wheelbase=2.520, steerRatio=18.64),
    dbc_dict('honda_nbox_2018_can_generated', None),
    flags=HondaFlags.SCM_CAR_STATE,
  )
  HONDA_ACCORD = HondaBoschPlatformConfig(
    [
      HondaCarDocs("Honda Accord 2018-22", "All", video_link="https://www.youtube.com/watch?v=mrUwlj3Mi58", min_steer_speed=3. * CV.MPH_TO_MS,
                   footnotes=[Footnote.MANUAL_MINSPEED]),
      HondaCarDocs("Honda Inspire 2018", "All", min_steer_speed=3. * CV.MPH_TO_MS),
      HondaCarDocs("Honda Accord Hybrid 2018-22", "All", min_steer_speed=3. * CV.MPH_TO_MS),
    ],
    # steerRatio: 11.82 is spec end-to-end
    CarSpecs(mass=3279 * CV.LB_TO_KG, wheelbase=2.83, steerRatio=16.33, centerToFrontRatio=0.39, tireStiffnessFactor=0.8467),
    dbc_dict('honda_accord_2018_can_generated', None),
    flags=HondaFlags.ALLOW_MANUAL_TRANS,
  )
  HONDA_ACCORD_11G = HondaBoschCANFDPlatformConfig(
    [
      HondaCarDocs("Honda Accord 2023-25", "All"),
      HondaCarDocs("Honda Accord Hybrid 2023-26", "All"),
    ],
    CarSpecs(mass=3477 * CV.LB_TO_KG, wheelbase=2.83, steerRatio=16.0, centerToFrontRatio=0.39),
  )
  HONDA_CIVIC_BOSCH = HondaBoschPlatformConfig(
    [
      HondaCarDocs("Honda Civic 2019-21", "All", video_link="https://www.youtube.com/watch?v=4Iz1Mz5LGF8",
                   footnotes=[Footnote.CIVIC_DIESEL], min_steer_speed=2. * CV.MPH_TO_MS),
      HondaCarDocs("Honda Civic Hatchback 2017-21", min_steer_speed=12. * CV.MPH_TO_MS,
                   footnotes=[Footnote.MANUAL_MINSPEED]),
    ],
    CarSpecs(mass=1326, wheelbase=2.7, steerRatio=15.38, centerToFrontRatio=0.4),  # steerRatio: 10.93 is end-to-end spec
    dbc_dict('honda_civic_hatchback_ex_2017_can_generated', None),
    flags=HondaFlags.ALLOW_MANUAL_TRANS,
  )
  HONDA_CIVIC_BOSCH_DIESEL = HondaBoschPlatformConfig(
    [],  # don't show in docs
    HONDA_CIVIC_BOSCH.specs,
    dbc_dict('honda_accord_2018_can_generated', None),
  )
  HONDA_CIVIC_2022 = HondaBoschPlatformConfig(
    [
      HondaCarDocs("Honda Civic 2022-26", "All", video_link="https://youtu.be/ytiOT5lcp6Q",
                   footnotes=[Footnote.MANUAL_MINSPEED]),
      HondaCarDocs("Honda Civic Hybrid 2025-26", "All"),
      HondaCarDocs("Honda Civic Hatchback 2022-26", "All", video_link="https://youtu.be/ytiOT5lcp6Q",
                   footnotes=[Footnote.MANUAL_MINSPEED]),
      HondaCarDocs("Honda Civic Hatchback Hybrid (Europe only) 2023", "All"),
      # TODO: Confirm 2024
      HondaCarDocs("Honda Civic Hatchback Hybrid 2025-26", "All"),
    ],
    HONDA_CIVIC_BOSCH.specs,
    dbc_dict('honda_civic_ex_2022_can_generated', None),
    flags=HondaFlags.BOSCH_RADARLESS | HondaFlags.ALLOW_MANUAL_TRANS
  )
  HONDA_CRV_5G = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda CR-V 2017-22", min_steer_speed=12. * CV.MPH_TO_MS)],
    # steerRatio: 12.3 is spec end-to-end
    CarSpecs(mass=3410 * CV.LB_TO_KG, wheelbase=2.66, steerRatio=16.0, centerToFrontRatio=0.41, tireStiffnessFactor=0.677),
    dbc_dict('honda_crv_ex_2017_can_generated', None, body_dbc='honda_crv_ex_2017_body_generated'),
    flags=HondaFlags.BOSCH_ALT_BRAKE | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_CRV_6G = HondaBoschCANFDPlatformConfig(
    [
      HondaCarDocs("Honda CR-V 2023-26", "All"),
      HondaCarDocs("Honda CR-V Hybrid 2023-27", "All"),
    ],
    CarSpecs(mass=1703, wheelbase=2.7, steerRatio=16.2, centerToFrontRatio=0.42),
  )
  HONDA_CRV_HYBRID = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda CR-V Hybrid 2017-22", min_steer_speed=12. * CV.MPH_TO_MS)],
    # mass: mean of 4 models in kg, steerRatio: 12.3 is spec end-to-end
    CarSpecs(mass=1667, wheelbase=2.66, steerRatio=16, centerToFrontRatio=0.41, tireStiffnessFactor=0.677),
    dbc_dict('honda_accord_2018_can_generated', None),
  )
  HONDA_HRV_3G = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda HR-V 2023-27", "All")],
    CarSpecs(mass=3125 * CV.LB_TO_KG, wheelbase=2.61, steerRatio=15.2, centerToFrontRatio=0.41, tireStiffnessFactor=0.5),
    dbc_dict('honda_civic_ex_2022_can_generated', None),
    flags=HondaFlags.BOSCH_RADARLESS,
  )
  HONDA_CITY_7G = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda City (Brazil only) 2023", "All")],
    CarSpecs(mass=1170, wheelbase=2.6, steerRatio=19.0, centerToFrontRatio=0.41, minSteerSpeed=23. * CV.KPH_TO_MS),
    dbc_dict('honda_bosch_radarless_generated', None),
    flags=HondaFlags.BOSCH_RADARLESS | HondaFlags.SCM_CAR_STATE,
  )
  ACURA_RDX_3G = HondaBoschPlatformConfig(
    [HondaCarDocs("Acura RDX 2019-21", "All", min_steer_speed=3. * CV.MPH_TO_MS)],
    CarSpecs(mass=4068 * CV.LB_TO_KG, wheelbase=2.75, steerRatio=11.95, centerToFrontRatio=0.41, tireStiffnessFactor=0.677),  # as spec
    dbc_dict('acura_rdx_2020_can_generated', None),
    flags=HondaFlags.BOSCH_ALT_BRAKE,
  )
  ACURA_RDX_3G_MMR = HondaBoschPlatformConfig(
    [HondaCarDocs("Acura RDX 2022-24, 2026", "All", min_steer_speed=70. * CV.KPH_TO_MS)],
    CarSpecs(mass=4079 * CV.LB_TO_KG, wheelbase=2.75, centerToFrontRatio=0.41, steerRatio=16.2),
    dbc_dict('honda_nbox_2018_can_generated', None),
    flags=HondaFlags.BOSCH_ALT_BRAKE | HondaFlags.BOSCH_ALT_RADAR | HondaFlags.SCM_CAR_STATE,
  )
  HONDA_INSIGHT = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda Insight 2019-22", "All", min_steer_speed=3. * CV.MPH_TO_MS)],
    CarSpecs(mass=2987 * CV.LB_TO_KG, wheelbase=2.7, steerRatio=15.0, centerToFrontRatio=0.39, tireStiffnessFactor=0.82),  # as spec
    dbc_dict('honda_insight_ex_2019_can_generated', None),
  )
  HONDA_E = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda e 2020", "All", min_steer_speed=3. * CV.MPH_TO_MS)],
    CarSpecs(mass=3338.8 * CV.LB_TO_KG, wheelbase=2.5, centerToFrontRatio=0.5, steerRatio=16.71, tireStiffnessFactor=0.82),
    dbc_dict('acura_rdx_2020_can_generated', None),
  )
  HONDA_E_ADVANCE = HondaBoschPlatformConfig(
    [],  # don't show in docs, base trim already in docs
    CarSpecs(mass=1527, wheelbase=2.538, centerToFrontRatio=0.5, steerRatio=16.71, tireStiffnessFactor=0.82),
    dbc_dict('honda_e_advance_2020_can_generated', None), # 8 bit LKAS_HUD in Advance trim
    flags=HondaFlags.SCM_CAR_STATE,
  )
  HONDA_PILOT_4G = HondaBoschCANFDPlatformConfig(
    [HondaCarDocs("Honda Pilot 2023-25", "All")],
    CarSpecs(mass=4660 * CV.LB_TO_KG, wheelbase=2.89, centerToFrontRatio=0.442, steerRatio=17.5),
  )
  # Mid-Model Refresh has more powerful EPS
  HONDA_PILOT_4G_MMR = HondaBoschCANFDPlatformConfig(
    [HondaCarDocs("Honda Pilot 2026", "All")],
    CarSpecs(mass=4528 * CV.LB_TO_KG, wheelbase=2.89, centerToFrontRatio=0.442, steerRatio=19.2),
  )
  HONDA_PASSPORT_4G = HondaBoschCANFDPlatformConfig(
    [HondaCarDocs("Honda Passport 2026", "All")],
    CarSpecs(mass=4620 * CV.LB_TO_KG, wheelbase=2.89, centerToFrontRatio=0.442, steerRatio=18.5),
  )
  HONDA_PRELUDE_6G = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda Prelude 2026", "All")],
    CarSpecs(mass=1480, wheelbase=2.605, steerRatio=13.65, centerToFrontRatio=0.37),
    dbc_dict('honda_bosch_radarless_generated', None),
    flags=HondaFlags.BOSCH_RADARLESS | HondaFlags.SCM_CAR_STATE,
  )
  ACURA_MDX_4G = HondaBoschPlatformConfig(
    [HondaCarDocs("Acura MDX 2022-24", "All", min_steer_speed=70. * CV.KPH_TO_MS)],
    CarSpecs(mass=4788 * CV.LB_TO_KG, wheelbase=2.89, steerRatio=15.8, centerToFrontRatio=0.428),  # as spec
    dbc_dict('honda_common_canfd_generated', None), # not CANFD car but shares same dbc
    flags=HondaFlags.BOSCH_ALT_RADAR | HondaFlags.SCM_CAR_STATE,
  )
  # mid-model refresh
  ACURA_MDX_4G_MMR = HondaBoschCANFDPlatformConfig(
    [HondaCarDocs("Acura MDX 2025-26", "All except Type S")],
    CarSpecs(mass=4544 * CV.LB_TO_KG, wheelbase=2.89, centerToFrontRatio=0.428, steerRatio=16.2),
  )
  HONDA_ODYSSEY_5G_MMR = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda Odyssey 2021-26", "All", min_steer_speed=70. * CV.KPH_TO_MS)],
    CarSpecs(mass=4590 * CV.LB_TO_KG, wheelbase=3.00, steerRatio=19.4, centerToFrontRatio=0.41),
    dbc_dict('honda_nbox_2018_can_generated', None),
    flags=HondaFlags.BOSCH_ALT_BRAKE | HondaFlags.BOSCH_ALT_RADAR | HondaFlags.SCM_CAR_STATE,
  )
  ACURA_TLX_2G = HondaBoschPlatformConfig(
    [HondaCarDocs("Acura TLX 2021-22", "All")],
    CarSpecs(mass=3982 * CV.LB_TO_KG, wheelbase=2.87, steerRatio=14.0, centerToFrontRatio=0.43),
    dbc_dict('acura_tlx_2021_can_generated', None),
    flags=HondaFlags.BOSCH_ALT_RADAR | HondaFlags.SCM_CAR_STATE,
  )
  # mid-model refresh
  ACURA_TLX_2G_MMR = HondaBoschCANFDPlatformConfig(
    [HondaCarDocs("Acura TLX 2025", "All")],
    CarSpecs(mass=3990 * CV.LB_TO_KG, wheelbase=2.87, centerToFrontRatio=0.43, steerRatio=13.7),
  )
  ACURA_ADX = HondaBoschPlatformConfig(
    [HondaCarDocs("Acura ADX 2025-26", "All")],
    CarSpecs(mass=3578 * CV.LB_TO_KG, wheelbase=2.65, steerRatio=17.6, centerToFrontRatio=0.43),
    dbc_dict('honda_bosch_radarless_generated', None),
    flags=HondaFlags.BOSCH_RADARLESS | HondaFlags.SCM_CAR_STATE,
  )
  HONDA_FIT_4G = HondaBoschPlatformConfig(
    [
      HondaCarDocs("Honda Fit (Taiwan) 2021", "All"),
      # TODO: add 2022-2023 fingerprints
      HondaCarDocs("Honda Fit (Taiwan) 2024-25", "All"),
    ],
    CarSpecs(mass=1229, wheelbase=2.53, steerRatio=19.7, centerToFrontRatio=0.39, minSteerSpeed=23. * CV.KPH_TO_MS),
    dbc_dict('honda_bosch_radarless_generated', None),
    flags=HondaFlags.BOSCH_RADARLESS | HondaFlags.SCM_CAR_STATE,
  )
  ACURA_INTEGRA = HondaBoschPlatformConfig(
    [HondaCarDocs("Acura Integra 2023-26", "All", footnotes=[Footnote.MANUAL_MINSPEED])],
    CarSpecs(mass=3146 * CV.LB_TO_KG, wheelbase=2.74, steerRatio=14.3, centerToFrontRatio=0.39),
    dbc_dict('honda_bosch_radarless_generated', None),
    flags=HondaFlags.BOSCH_RADARLESS | HondaFlags.ALLOW_MANUAL_TRANS | HondaFlags.SCM_CAR_STATE,
  )
  HONDA_ODYSSEY_RC5 = HondaBoschPlatformConfig(
    [HondaCarDocs("Honda Odyssey (Japan) 2023-25", "All")],
    CarSpecs(mass=1935, wheelbase=2.9, steerRatio=17.3, centerToFrontRatio=0.44, tireStiffnessFactor=0.82),  # ratio learned on a real car
    dbc_dict('honda_odyssey_rc5_can_generated', None),
    flags=HondaFlags.BOSCH_RADARLESS | HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.SCM_CAR_STATE,
  )

  # Nidec Cars
  ACURA_ILX = HondaNidecPlatformConfig(
    [HondaCarDocs("Acura ILX 2016-19", "AcuraWatch Plus", min_steer_speed=25. * CV.MPH_TO_MS)],
    CarSpecs(mass=3095 * CV.LB_TO_KG, wheelbase=2.67, steerRatio=18.61, centerToFrontRatio=0.37, tireStiffnessFactor=0.72),  # 15.3 is spec end-to-end
    dbc_dict('acura_ilx_2016_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_CRV = HondaNidecPlatformConfig(
    [HondaCarDocs("Honda CR-V 2015-16", "Touring Trim", min_steer_speed=12. * CV.MPH_TO_MS)],
    CarSpecs(mass=3572 * CV.LB_TO_KG, wheelbase=2.62, steerRatio=16.89, centerToFrontRatio=0.41, tireStiffnessFactor=0.444),  # as spec
    dbc_dict('honda_crv_touring_2016_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_CRV_EU = HondaNidecPlatformConfig(
    [],  # Euro version of CRV Touring, don't show in docs
    HONDA_CRV.specs,
    dbc_dict('honda_crv_executive_2016_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_CRV_SA = HondaNidecPlatformConfig(
    [],  # South Africa version of CRV Touring, don't show in docs
    HONDA_CRV.specs.override(mass=1575, wheelbase=2.63),
    dbc_dict('acura_rdx_2018_can_generated', 'acura_ilx_2016_nidec'),  # different gearbox message from USA CRV
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_FIT = HondaNidecPlatformConfig(
    [HondaCarDocs("Honda Fit 2018-20", min_steer_speed=12. * CV.MPH_TO_MS)],
    CarSpecs(mass=2644 * CV.LB_TO_KG, wheelbase=2.53, steerRatio=13.06, centerToFrontRatio=0.39, tireStiffnessFactor=0.75),
    dbc_dict('honda_fit_ex_2018_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.HAS_ALL_DOOR_STATES | HondaFlags.ALLOW_MANUAL_TRANS,
  )
  HONDA_FREED = HondaNidecPlatformConfig(
    [HondaCarDocs("Honda Freed 2020", min_steer_speed=12. * CV.MPH_TO_MS)],
    CarSpecs(mass=3086. * CV.LB_TO_KG, wheelbase=2.74, steerRatio=13.06, centerToFrontRatio=0.39, tireStiffnessFactor=0.75),  # mostly copied from FIT
    dbc_dict('honda_fit_ex_2018_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES,
  )
  HONDA_HRV = HondaNidecPlatformConfig(
    [HondaCarDocs("Honda HR-V 2019-22", min_steer_speed=12. * CV.MPH_TO_MS)],
    HONDA_HRV_3G.specs,
    dbc_dict('honda_fit_ex_2018_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES,
  )
  HONDA_ODYSSEY = HondaNidecPlatformConfig(
    [HondaCarDocs("Honda Odyssey 2018-20")],
    CarSpecs(mass=1900, wheelbase=3.0, steerRatio=14.35, centerToFrontRatio=0.41, tireStiffnessFactor=0.82),
    dbc_dict('honda_odyssey_exl_2018_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_PCM_ACCEL | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_ODYSSEY_CHN = HondaNidecPlatformConfig(
    [],  # Chinese version of Odyssey, don't show in docs
    HONDA_ODYSSEY.specs,
    dbc_dict('honda_odyssey_extreme_edition_2018_china_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES,
  )
  HONDA_ODYSSEY_TWN = HondaNidecPlatformConfig(
    [
      HondaCarDocs("Honda Odyssey (Taiwan) 2018-19, 2021"),
      HondaCarDocs("Honda Odyssey (Singapore) 2021")
    ],
    CarSpecs(mass=1865, wheelbase=2.9, steerRatio=14.35, centerToFrontRatio=0.44, tireStiffnessFactor=0.82),
    dbc_dict('honda_odyssey_twn_2018_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.SCM_CAR_STATE,
  )
  ACURA_RDX = HondaNidecPlatformConfig(
    [HondaCarDocs("Acura RDX 2016-18", "AcuraWatch Plus", min_steer_speed=12. * CV.MPH_TO_MS)],
    CarSpecs(mass=3925 * CV.LB_TO_KG, wheelbase=2.68, steerRatio=15.0, centerToFrontRatio=0.38, tireStiffnessFactor=0.444),  # as spec
    dbc_dict('acura_rdx_2018_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_PILOT = HondaNidecPlatformConfig(
    [
      HondaCarDocs("Honda Pilot 2016-22", min_steer_speed=12. * CV.MPH_TO_MS),
      HondaCarDocs("Honda Passport 2019-25", "All", min_steer_speed=12. * CV.MPH_TO_MS),
    ],
    CarSpecs(mass=4278 * CV.LB_TO_KG, wheelbase=2.82, centerToFrontRatio=0.428, steerRatio=18.0, tireStiffnessFactor=0.444),  # spec is 16, but it learns higher
    dbc_dict('acura_ilx_2016_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_RIDGELINE = HondaNidecPlatformConfig(
    [HondaCarDocs("Honda Ridgeline 2017-26", min_steer_speed=12. * CV.MPH_TO_MS)],
    CarSpecs(mass=4515 * CV.LB_TO_KG, wheelbase=3.18, centerToFrontRatio=0.41, steerRatio=15.59, tireStiffnessFactor=0.444),  # as spec
    dbc_dict('acura_ilx_2016_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.HAS_ALL_DOOR_STATES,
  )
  HONDA_CIVIC = HondaNidecPlatformConfig(
    [HondaCarDocs("Honda Civic 2016-18", min_steer_speed=12. * CV.MPH_TO_MS, video_link="https://youtu.be/-IkImTe1NYE")],
    CarSpecs(mass=1326, wheelbase=2.70, centerToFrontRatio=0.4, steerRatio=15.38),  # 10.93 is end-to-end spec
    dbc_dict('honda_civic_touring_2016_can_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.HAS_ALL_DOOR_STATES
  )
  ACURA_RLX = HondaNidecPlatformConfig(
    [HondaCarDocs("Acura RLX Hybrid 2018", "All")],
    CarSpecs(mass=4380 * CV.LB_TO_KG, wheelbase=2.85, steerRatio=19.1, centerToFrontRatio=0.43),  # spec is 13.9, but real cars learn higher
    dbc_dict('honda_odyssey_twn_2018_generated', 'acura_ilx_2016_nidec'),
    flags=HondaFlags.HYBRID | HondaFlags.NIDEC_ALT_SCM_MESSAGES | HondaFlags.SCM_CAR_STATE,
  )

  # FrogPilot variables
  ACURA_ADX_MODIFIED = ACURA_ADX.override(car_docs=[])
  ACURA_ILX_MODIFIED = ACURA_ILX.override(car_docs=[])
  ACURA_INTEGRA_MODIFIED = ACURA_INTEGRA.override(car_docs=[])
  ACURA_MDX_4G_MMR_MODIFIED = ACURA_MDX_4G_MMR.override(car_docs=[])
  ACURA_MDX_4G_MODIFIED = ACURA_MDX_4G.override(car_docs=[])
  ACURA_RDX_3G_MMR_MODIFIED = ACURA_RDX_3G_MMR.override(car_docs=[])
  ACURA_RDX_3G_MODIFIED = ACURA_RDX_3G.override(car_docs=[])
  ACURA_RDX_MODIFIED = ACURA_RDX.override(car_docs=[])
  ACURA_RLX_MODIFIED = ACURA_RLX.override(car_docs=[])
  ACURA_TLX_2G_MMR_MODIFIED = ACURA_TLX_2G_MMR.override(car_docs=[])
  ACURA_TLX_2G_MODIFIED = ACURA_TLX_2G.override(car_docs=[])
  HONDA_ACCORD_11G_MODIFIED = HONDA_ACCORD_11G.override(car_docs=[])
  HONDA_ACCORD_MODIFIED = HONDA_ACCORD.override(car_docs=[])
  HONDA_CITY_7G_MMR = HONDA_CITY_7G.override(car_docs=[HondaCarDocs("Honda City (Brazil only) 2025")])
  HONDA_CITY_7G_MMR_MODIFIED = HONDA_CITY_7G_MMR.override(car_docs=[])
  HONDA_CITY_7G_MODIFIED = HONDA_CITY_7G.override(car_docs=[])
  HONDA_CIVIC_2022_MODIFIED = HONDA_CIVIC_2022.override(car_docs=[])
  HONDA_CIVIC_BOSCH_DIESEL_MODIFIED = HONDA_CIVIC_BOSCH_DIESEL.override(car_docs=[])
  HONDA_CIVIC_BOSCH_MODIFIED = HONDA_CIVIC_BOSCH.override(car_docs=[])
  HONDA_CIVIC_MODIFIED = HONDA_CIVIC.override(car_docs=[])
  HONDA_CLARITY = HondaNidecPlatformConfig(
    [HondaCarDocs("Honda Clarity Plug-in Hybrid 2018-21", "All", min_steer_speed=3. * CV.MPH_TO_MS)],
    CarSpecs(mass=4055.5 * CV.LB_TO_KG, wheelbase=2.75, steerRatio=16.5, centerToFrontRatio=0.43,  # measured on real cars, spec is 12.72
             tireStiffnessFactor=0.6),
    dbc_dict("honda_clarity_hybrid_2018_can_generated", "acura_ilx_2016_nidec"),
    flags=HondaFlags.HAS_ALL_DOOR_STATES | HondaFlags.HYBRID | HondaFlags.SCM_CAR_STATE,
  )
  HONDA_CLARITY_MODIFIED = HONDA_CLARITY.override(car_docs=[])
  HONDA_CRV_5G_MODIFIED = HONDA_CRV_5G.override(car_docs=[])
  HONDA_CRV_6G_MODIFIED = HONDA_CRV_6G.override(car_docs=[])
  HONDA_CRV_EU_MODIFIED = HONDA_CRV_EU.override(car_docs=[])
  HONDA_CRV_HYBRID_MODIFIED = HONDA_CRV_HYBRID.override(car_docs=[])
  HONDA_CRV_MODIFIED = HONDA_CRV.override(car_docs=[])
  HONDA_CRV_SA_MODIFIED = HONDA_CRV_SA.override(car_docs=[])
  HONDA_E_ADVANCE_MODIFIED = HONDA_E_ADVANCE.override(car_docs=[])
  HONDA_E_MODIFIED = HONDA_E.override(car_docs=[])
  HONDA_FIT_4G_MODIFIED = HONDA_FIT_4G.override(car_docs=[])
  HONDA_FIT_MODIFIED = HONDA_FIT.override(car_docs=[])
  HONDA_FREED_MODIFIED = HONDA_FREED.override(car_docs=[])
  HONDA_HRV_3G_MODIFIED = HONDA_HRV_3G.override(car_docs=[])
  HONDA_HRV_MODIFIED = HONDA_HRV.override(car_docs=[])
  HONDA_INSIGHT_MODIFIED = HONDA_INSIGHT.override(car_docs=[])
  HONDA_NBOX_2G_MODIFIED = HONDA_NBOX_2G.override(car_docs=[])
  HONDA_NVAN_MODIFIED = HONDA_NVAN.override(car_docs=[])
  HONDA_ODYSSEY_5G_MMR_MODIFIED = HONDA_ODYSSEY_5G_MMR.override(car_docs=[])
  HONDA_ODYSSEY_CHN_MODIFIED = HONDA_ODYSSEY_CHN.override(car_docs=[])
  HONDA_ODYSSEY_MODIFIED = HONDA_ODYSSEY.override(car_docs=[])
  HONDA_ODYSSEY_RC5_MODIFIED = HONDA_ODYSSEY_RC5.override(car_docs=[])
  HONDA_ODYSSEY_TWN_MODIFIED = HONDA_ODYSSEY_TWN.override(car_docs=[])
  HONDA_PASSPORT_4G_MODIFIED = HONDA_PASSPORT_4G.override(car_docs=[])
  HONDA_PILOT_4G_MMR_MODIFIED = HONDA_PILOT_4G_MMR.override(car_docs=[])
  HONDA_PILOT_4G_MODIFIED = HONDA_PILOT_4G.override(car_docs=[])
  HONDA_PILOT_MODIFIED = HONDA_PILOT.override(car_docs=[])
  HONDA_PRELUDE_6G_MODIFIED = HONDA_PRELUDE_6G.override(car_docs=[])
  HONDA_RIDGELINE_MODIFIED = HONDA_RIDGELINE.override(car_docs=[])


HONDA_NIDEC_ALT_PCM_ACCEL = CAR.with_flags(HondaFlags.NIDEC_ALT_PCM_ACCEL)
HONDA_NIDEC_ALT_SCM_MESSAGES = CAR.with_flags(HondaFlags.NIDEC_ALT_SCM_MESSAGES)
HONDA_BOSCH = CAR.with_flags(HondaFlags.BOSCH)
HONDA_BOSCH_RADARLESS = CAR.with_flags(HondaFlags.BOSCH_RADARLESS)
HONDA_BOSCH_CANFD = CAR.with_flags(HondaFlags.BOSCH_CANFD)
HONDA_BOSCH_ALT_RADAR = CAR.with_flags(HondaFlags.BOSCH_ALT_RADAR)
HONDA_SCM_CAR_STATE = CAR.with_flags(HondaFlags.SCM_CAR_STATE)

# FrogPilot variables
# comma's names mean stock hardware, so a modified car, such as one with a comma pedal, goes by another name
MODIFIED_CARS = {CAR[modified.removesuffix("_MODIFIED")]: modified for modified in CAR if modified.endswith("_MODIFIED")}


DBC = CAR.create_dbc_map()


STEER_THRESHOLD = {
  # default is 1200, overrides go here
  CAR.ACURA_RDX: 400,
  CAR.HONDA_CRV_EU: 400,
  CAR.HONDA_CRV_SA: 400,
  CAR.HONDA_ACCORD_11G: 600,
  CAR.HONDA_PILOT_4G: 600,
  CAR.HONDA_PILOT_4G_MMR: 600,
  CAR.HONDA_PASSPORT_4G: 600,
  CAR.ACURA_MDX_4G_MMR: 600,
  CAR.HONDA_CRV_6G: 600,
  CAR.HONDA_CITY_7G: 600,
  CAR.HONDA_NBOX_2G: 600,
  CAR.HONDA_NVAN: 600,
}

# Parts of cars no log shows FrogPilot steering yet
UNTESTED_PARTS = (b'36161-TYF-J020\x00\x00', b'36802-TBJ-A020\x00\x00', b'36802-TYF-J020\x00\x00', b'77959-TBF-A030\x00\x00')


HONDA_ALT_VERSION_REQUEST = bytes([uds.SERVICE_TYPE.READ_DATA_BY_IDENTIFIER]) + \
  p16(0xF112)
HONDA_ALT_VERSION_RESPONSE = bytes([uds.SERVICE_TYPE.READ_DATA_BY_IDENTIFIER + 0x40]) + \
  p16(0xF112)


FW_QUERY_CONFIG = FwQueryConfig(
  requests=[
    # Currently used to fingerprint
    Request(
      [StdQueries.UDS_VERSION_REQUEST],
      [StdQueries.UDS_VERSION_RESPONSE],
      bus=1,
    ),

    # Data collection requests:
    # Log manufacturer-specific identifier for current ECUs
    Request(
      [HONDA_ALT_VERSION_REQUEST],
      [HONDA_ALT_VERSION_RESPONSE],
      bus=1,
      logging=True,
    ),
    # Nidec and CAN FD PT bus
    Request(
      [StdQueries.UDS_VERSION_REQUEST],
      [StdQueries.UDS_VERSION_RESPONSE],
      bus=0,
      auxiliary=True,
    ),
    # Bosch PT bus
    Request(
      [StdQueries.UDS_VERSION_REQUEST],
      [StdQueries.UDS_VERSION_RESPONSE],
      bus=1,
      obd_multiplexing=False,
    ),
  ],
  # We lose these ECUs without the comma power on these cars.
  # Note that we still attempt to match with them when they are present
  # This is or'd with (ALL_ECUS - ESSENTIAL_ECUS) from fw_versions.py
  non_essential_ecus={
    Ecu.eps: [CAR.ACURA_RDX_3G, CAR.HONDA_ACCORD, CAR.HONDA_E, CAR.HONDA_E_ADVANCE, CAR.ACURA_MDX_4G, *HONDA_BOSCH_ALT_RADAR,
              *HONDA_BOSCH_RADARLESS, *HONDA_BOSCH_CANFD],
    Ecu.vsa: [CAR.ACURA_RDX_3G, CAR.HONDA_ACCORD, CAR.HONDA_CIVIC, CAR.HONDA_CIVIC_BOSCH, CAR.HONDA_CRV_5G, CAR.HONDA_CRV_HYBRID, CAR.HONDA_E,
              CAR.HONDA_E_ADVANCE, CAR.HONDA_INSIGHT, CAR.HONDA_NBOX_2G, CAR.HONDA_NVAN, CAR.ACURA_MDX_4G, *HONDA_BOSCH_ALT_RADAR,
              *HONDA_BOSCH_RADARLESS, *HONDA_BOSCH_CANFD],
  },
  extra_ecus=[
    (Ecu.combinationMeter, 0x18da60f1, None),
    (Ecu.programmedFuelInjection, 0x18da10f1, None),
    # The only other ECU on PT bus accessible by camera on radarless Civic
    # This is likely a manufacturer-specific sub-address implementation: the camera responds to this and 0x18dab0f1
    # Unclear what the part number refers to: 8S103 is 'Camera Set Mono', while 36160 is 'Camera Monocular - Honda'
    # TODO: add query back, camera does not support querying both in parallel and 0x18dab0f1 often fails to respond
    # (Ecu.unknown, 0x18DAB3F1, None),
  ],
)

# FrogPilot variables
STEER_THRESHOLD[CAR.HONDA_CITY_7G_MMR] = STEER_THRESHOLD[CAR.HONDA_CITY_7G]
STEER_THRESHOLD.update({modified: STEER_THRESHOLD[stock] for stock, modified in MODIFIED_CARS.items() if stock in STEER_THRESHOLD})
