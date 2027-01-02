import openpilot.cereal.messaging as messaging

from opendbc.car.gm.values import GMFlags
from opendbc.car.honda.values import HondaFlags
from opendbc.car.hyundai.values import TACO_TORQUE_HACK_CARS
from opendbc.car.structs import car
from opendbc.car.subaru.values import SubaruFlags
from opendbc.car.toyota.values import DSU_HARNESS_CAR, ToyotaFlags
from openpilot.common.version import ALWAYS_SHARING_BRANCHES

TransmissionType = car.CarParams.TransmissionType

ADVANCED_FROGPILOT_HOURS = 100       # h, driven with FrogPilot before the starting "Settings Level" is "Advanced", as on FrogPilot 0.9.7
CRUISE_HOLD_DELAY = 0.4              # s, a cruise button pressed this long is held. On real Toyotas most taps change the set speed by 0.35 s, holds after 0.52
CRUISE_ON_DELAY = 0.2                # s, cruise on for less than this was turned on by the press. On real Toyotas it comes on up to 0.03 s before the button
CRUISE_STILL_ON_CHIME_TIME = 0.5     # s, "Steer Now" asks for its chime this long, past the 0.2 s that openpilot's own turn-off sound covers it
LOCK_DOORS_ATTEMPTS = 5              # lock messages sent after a drive before openpilot stops, since some cars never report their doors as locked
LOCK_DOORS_GIVE_UP_DELAY = 15 * 60.  # s, the car has been off for this long when openpilot stops trying to lock it, so the cameras don't drain its battery
LOCK_DOORS_RETRY_DELAY = 1.          # s, the time between two lock messages. A car moves its locks after 0.2 s and reports them within 1 s
PEDAL_FAULT_DELAY = 1.               # s, a comma pedal's fault turns openpilot off once it has lasted this long
REGEN_LIMITED_DELAY = 0.5            # s, the driver is told to brake once the car has slowed too little for this long
REGEN_LIMITED_MARGIN = 0.1           # m/s^2, the car slows too little once it slows by this much less than the plan asks
REGEN_LIMITED_MIN_SPEED = 1.         # m/s, slowing too little only counts above this speed
STANDARD_FROGPILOT_HOURS = 50        # h, driven with FrogPilot before the starting "Settings Level" is "Standard", as on FrogPilot 0.9.7
STANDARD_OPENPILOT_HOURS = 100       # h, driven with openpilot in all before the starting "Settings Level" is "Standard", as on FrogPilot 0.9.7
STEERING_ONLY_NOTE_DELAY = 5.        # s, the note that openpilot only steers waits this long, until comma's start message is over
SUBARU_SNG_DELAY = 0.5               # s, a Subaru's camera is told that the car still rolls once it has stood still this long, since hold starts after 1 to 4 s

DEFAULT_MODEL_NAME = "Crumbly Cheddar"

HIDDEN_BRANCH_PREFIXES = ("FrogPilot-Development", "FrogPilot-Vetting")

PEDAL_FLAGS = {
  "gm": GMFlags.HAS_PEDAL,
  "honda": HondaFlags.HAS_PEDAL,
  "toyota": ToyotaFlags.HAS_PEDAL,
}

SHARE_DATA_NOTICE_NAME = "ShareDataNotice"

TUNING_LEVELS = {
  "MINIMAL": 0,
  "STANDARD": 1,
  "ADVANCED": 2,
  "DEVELOPER": 3,
}

SETTINGS: dict[str, dict] = {
  "CustomThemes": {
    "cars": None,
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "DeviceManagement": {
    "cars": None,
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "DisableOnroadUploads": {
    "cars": None,
    "parent": "NoUploads",
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "LockDoors": {
    "cars": None,
    "parent": "ToyotaDoors",
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "LockDoorsTimer": {
    "cars": lambda CP: CP.brand == "toyota" and not CP.dashcamOnly,
    "parent": None,
    "stock_value": 0.0,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "NoLogging": {
    "cars": None,
    "parent": "DeviceManagement",
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "NoUploads": {
    "cars": None,
    "parent": "DeviceManagement",
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "PickedCar": {
    "cars": lambda CP: CP.brand == "mock" or CP.fingerprintSource == car.CarParams.FingerprintSource.fixed,
    "parent": None,
    "stock_value": None,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "QOLLongitudinal": {
    "cars": lambda CP: CP.brand == "toyota" and CP.openpilotLongitudinalControl,
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["STANDARD"],
  },
  "ReverseCruise": {
    "cars": lambda CP: CP.brand == "toyota",
    "parent": "QOLLongitudinal",
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["STANDARD"],
  },
  "ShareFrogPilotData": {
    "cars": None,
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "SubaruSNG": {
    "cars": lambda CP: CP.brand == "subaru" and bool(CP.flags & SubaruFlags.SNG),
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["ADVANCED"],
  },
  "TacoTorqueHack": {
    "cars": lambda CP: CP.carFingerprint.removesuffix("_MODIFIED") in TACO_TORQUE_HACK_CARS,
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["ADVANCED"],
  },
  "ToyotaDoors": {
    "cars": lambda CP: CP.brand == "toyota" and not CP.dashcamOnly and CP.transmissionType != TransmissionType.manual,
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "ToyotaDSUBypass": {
    "cars": lambda CP: CP.carFingerprint in DSU_HARNESS_CAR and not CP.flags & ToyotaFlags.SMART_DSU,
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["ADVANCED"],
  },
  "UnlockDoors": {
    "cars": None,
    "parent": "ToyotaDoors",
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
}


class FrogPilotSettings:
  def __init__(self, params):
    if params.get_bool("TuningLevelConfirmed"):
      self.tuning_level = params.get("TuningLevel", return_default=True)
    else:
      self.tuning_level = TUNING_LEVELS["ADVANCED"]

    CP_bytes = params.get("CarParams") or params.get("CarParamsPersistent")

    if CP_bytes:
      self.CP = messaging.log_from_bytes(CP_bytes, car.CarParams)
    else:
      self.CP = None

    self.params = params

  def applies(self, key):
    return self.is_for_car(key) and self.tuning_level >= SETTINGS[key]["tuning_level"]

  def get_value(self, key):
    parent = SETTINGS[key]["parent"]

    if not self.is_for_car(key) or (parent is not None and not self.get_value(parent)):
      return SETTINGS[key]["stock_value"]
    elif self.applies(key):
      return self.params.get(key, return_default=True)
    else:
      return self.params.get_default_value(key)

  def is_for_car(self, key):
    cars = SETTINGS[key]["cars"]

    return cars is None or (self.CP is not None and cars(self.CP))


def compute_toggles(params):
  settings = FrogPilotSettings(params)

  toggles = {}
  toggles["custom_themes"] = settings.get_value("CustomThemes")
  toggles["lock_doors"] = settings.get_value("LockDoors")
  toggles["reverse_cruise_increase"] = settings.get_value("ReverseCruise")
  toggles["share_frogpilot_data"] = get_share_data(params)
  toggles["subaru_sng"] = settings.get_value("SubaruSNG")
  toggles["unlock_doors"] = settings.get_value("UnlockDoors")

  toggles["tuning_level"] = settings.tuning_level

  toggles["lock_doors_timer"] = settings.get_value("LockDoorsTimer")

  toggles["applies"] = {key: settings.applies(key) for key in SETTINGS}

  return toggles


def get_share_data(params):
  share_data = params.get("ShareFrogPilotData")

  if not share_data and is_sharing_always_on(params) and SHARE_DATA_NOTICE_NAME in params.get("SeenDescriptions", return_default=True):
    return True
  else:
    return share_data


def get_starting_level(params):
  frogpilot_hours = params.get("FrogPilotStats", return_default=True).get("FrogPilotSeconds", 0) / (60 * 60)

  openpilot_stats = params.get("ApiCache_DriveStats")

  if openpilot_stats:
    openpilot_hours = openpilot_stats["all"]["minutes"] / 60
  else:
    openpilot_hours = 0

  # A lower level would hide a setting that was changed before the pick, and stop using it
  changed_levels = set()
  for key, setting in SETTINGS.items():
    if params.get(key, return_default=True) != params.get_default_value(key):
      changed_levels.add(setting["tuning_level"])

  if frogpilot_hours >= ADVANCED_FROGPILOT_HOURS or TUNING_LEVELS["ADVANCED"] in changed_levels:
    return "ADVANCED"
  elif frogpilot_hours >= STANDARD_FROGPILOT_HOURS or openpilot_hours >= STANDARD_OPENPILOT_HOURS or TUNING_LEVELS["STANDARD"] in changed_levels:
    return "STANDARD"
  else:
    return "MINIMAL"


def is_sharing_always_on(params):
  return params.get("GitBranch") in ALWAYS_SHARING_BRANCHES
