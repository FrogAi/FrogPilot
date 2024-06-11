from openpilot.selfdrive.car.gm.values import CC_ONLY_CAR

from openpilot.frogpilot.common import frogpilot_variables


def are_uploads_paused(params):
  return params.get_bool("NoUploads") and not params.get_bool("DisableOnroadUploads")


def has_pedal(CP):
  return bool(CP.flags & frogpilot_variables.PEDAL_FLAGS.get(CP.carName, 0))


def holds_one_speed(CP):
  return CP.carFingerprint in CC_ONLY_CAR and not CP.openpilotLongitudinalControl


def is_pedal_missing(CP, params):
  # A GM with ACC only uses its pedal to pull away from a stop
  if CP.carName == "gm" and CP.carFingerprint not in CC_ONLY_CAR:
    return False

  # A Toyota uses its pedal only while openpilot controls the speed
  if CP.carName == "toyota" and not CP.openpilotLongitudinalControl:
    return False

  return not has_pedal(CP) and params.get("PedalCar", encoding="utf-8") == CP.carFingerprint.removesuffix("_MODIFIED")


def remember_pedal(CP, params):
  if has_pedal(CP):
    params.put("PedalCar", CP.carFingerprint.removesuffix("_MODIFIED"))
    params.remove("Offroad_PedalMissing")
