import json

from cereal import car
from openpilot.selfdrive.car.gm.values import GMFlags
from openpilot.selfdrive.car.honda.values import HondaFlags
from openpilot.selfdrive.car.hyundai.values import TACO_TORQUE_HACK_CARS
from openpilot.selfdrive.car.subaru.values import SubaruFlags
from openpilot.selfdrive.car.toyota.values import DSU_HARNESS_CAR, ToyotaFlags

from openpilot.frogpilot.common import frogpilot_stats, frogpilot_utilities

TransmissionType = car.CarParams.TransmissionType

CRUISE_HOLD_DELAY = 0.4              # s, a cruise button pressed this long is held. On real Toyotas most taps change the set speed by 0.35 s, holds after 0.52
CRUISE_ON_DELAY = 0.2                # s, cruise on for less than this was turned on by the press. On real Toyotas it comes on up to 0.03 s before the button
CRUISE_STILL_ON_CHIME_TIME = 0.5     # s, "Steer Now" asks for its chime this long, past the 0.2 s that openpilot's own turn-off sound covers it
LOCK_DOORS_ATTEMPTS = 5              # lock messages sent after a drive before openpilot stops, since some cars never report their doors as locked
LOCK_DOORS_GIVE_UP_DELAY = 15 * 60.  # s, the car has been off for this long when openpilot stops trying to lock it, so the cameras don't drain its battery
LOCK_DOORS_RETRY_DELAY = 1.          # s, the time between two lock messages. A car moves its locks after 0.2 s and reports them within 1 s
PEDAL_FAULT_DELAY = 1.               # s, a comma pedal's fault turns openpilot off once it has lasted this long
REGEN_LIMITED_DELAY = 0.5            # s, the driver is told to brake once the car has slowed too little for this long
REGEN_LIMITED_MARGIN = 0.3           # m/s^2, the car slows too little once it slows by this much less than the plan asks
REGEN_LIMITED_MIN_SPEED = 1.         # m/s, slowing too little only counts above this speed
STEERING_ONLY_NOTE_DELAY = 5.        # s, the note that openpilot only steers waits this long, until comma's start message is over
SUBARU_SNG_DELAY = 0.5               # s, a Subaru's camera is told that the car still rolls once it has stood still this long, since hold starts after 1 to 4 s

PEDAL_FLAGS = {
  "gm": GMFlags.HAS_PEDAL,
  "honda": HondaFlags.HAS_PEDAL,
  "toyota": ToyotaFlags.HAS_PEDAL,
}

TUNING_LEVELS = {
  "MINIMAL": 0,
  "STANDARD": 1,
  "ADVANCED": 2,
  "DEVELOPER": 3,
}

DEFAULTS = {
  "AutomaticUpdates": (bool, "1"),
  "CustomThemes": (bool, "1"),
  "DeviceManagement": (bool, "1"),
  "DisableOnroadUploads": (bool, "0"),
  "LockDoors": (bool, "1"),
  "LockDoorsTimer": (float, "0.0"),
  "NoLogging": (bool, "0"),
  "NoUploads": (bool, "0"),
  "PickedCar": (json.loads, None),
  "QOLLongitudinal": (bool, "1"),
  "ReverseCruise": (bool, "0"),
  "SeenDescriptions": (json.loads, "[]"),
  "ShareFrogPilotData": (bool, None),
  "SubaruSNG": (bool, "1"),
  "TacoTorqueHack": (bool, "0"),
  "ToyotaDoors": (bool, "1"),
  "ToyotaDSUBypass": (bool, "0"),
  "TuningLevel": (int, "0"),
  "TuningLevelConfirmed": (bool, "0"),
  "UnlockDoors": (bool, "1"),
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
    "cars": lambda CP: CP.carName == "toyota" and not CP.dashcamOnly,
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
    "cars": lambda CP: CP.carName == "mock" or CP.fingerprintSource == car.CarParams.FingerprintSource.fixed,
    "parent": None,
    "stock_value": None,
    "tuning_level": TUNING_LEVELS["MINIMAL"],
  },
  "QOLLongitudinal": {
    "cars": lambda CP: CP.carName == "toyota" and CP.openpilotLongitudinalControl,
    "parent": None,
    "stock_value": False,
    "tuning_level": TUNING_LEVELS["STANDARD"],
  },
  "ReverseCruise": {
    "cars": lambda CP: CP.carName == "toyota",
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
    "cars": lambda CP: CP.carName == "subaru" and bool(CP.flags & SubaruFlags.SNG),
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
    "cars": lambda CP: CP.carName == "toyota" and not CP.dashcamOnly and CP.transmissionType != TransmissionType.manual,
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
      self.tuning_level = get_param(params, "TuningLevel")
    else:
      self.tuning_level = TUNING_LEVELS["ADVANCED"]

    CP_bytes = params.get("CarParams") or params.get("CarParamsPersistent")

    if CP_bytes:
      with car.CarParams.from_bytes(CP_bytes) as CP:
        self.CP = CP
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
      return get_param(self.params, key)
    else:
      return get_default_value(key)

  def is_for_car(self, key):
    cars = SETTINGS[key]["cars"]

    return cars is None or (self.CP is not None and cars(self.CP))


def cast(key, value):
  value_type = DEFAULTS[key][0]

  if value_type is bool:
    return value == "1"
  else:
    return value_type(value)


def compute_toggles(params):
  settings = FrogPilotSettings(params)

  toggles = {}
  toggles["custom_themes"] = settings.get_value("CustomThemes")
  toggles["holds_one_speed"] = settings.CP is not None and frogpilot_utilities.holds_one_speed(settings.CP)
  toggles["lock_doors"] = settings.get_value("LockDoors")
  toggles["reverse_cruise_increase"] = settings.get_value("ReverseCruise")
  toggles["share_frogpilot_data"] = settings.get_value("ShareFrogPilotData")
  toggles["subaru_sng"] = settings.get_value("SubaruSNG")
  toggles["unlock_doors"] = settings.get_value("UnlockDoors")

  toggles["tuning_level"] = settings.tuning_level

  if not params.get_bool("TuningLevelConfirmed"):
    toggles["changed_level"] = get_changed_level(params)

  toggles["lock_doors_timer"] = settings.get_value("LockDoorsTimer")

  toggles["applies"] = {key: settings.applies(key) for key in SETTINGS}

  toggles["stats"] = frogpilot_stats.get_rows()

  return toggles


def get_changed_level(params):
  changed_level = TUNING_LEVELS["MINIMAL"]

  for key, setting in SETTINGS.items():
    if get_param(params, key) != get_default_value(key):
      changed_level = max(changed_level, setting["tuning_level"])

  return changed_level


def get_default_value(key):
  default = DEFAULTS[key][1]

  if default is None:
    return None
  else:
    return cast(key, default)


def get_param(params, key):
  value = params.get(key, encoding="utf-8")

  if value is None:
    return get_default_value(key)
  else:
    return cast(key, value)
