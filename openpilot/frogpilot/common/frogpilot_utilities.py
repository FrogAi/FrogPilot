from opendbc.car.gm.values import CC_ONLY_CAR
from opendbc.car.hyundai.values import TACO_TORQUE_HACK_CARS, HyundaiSafetyFlags

from openpilot.frogpilot.common import frogpilot_variables


def apply_taco_torque_hack(CI, params):
  settings = frogpilot_variables.FrogPilotSettings(params)
  settings.CP = CI.CP

  if not settings.get_value("TacoTorqueHack"):
    return CI

  CI.CP.carFingerprint = TACO_TORQUE_HACK_CARS[CI.CP.carFingerprint.removesuffix("_MODIFIED")]
  CI.CP.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CANFD_TACO_TORQUE_HACK.value

  return type(CI)(CI.CP)


def are_uploads_paused(params):
  return params.get_bool("NoUploads") and not params.get_bool("DisableOnroadUploads")


def forget_pedal(params):
  params.remove("Offroad_PedalMissing")
  params.remove("PedalCar")


def has_pedal(CP):
  return bool(CP.flags & frogpilot_variables.PEDAL_FLAGS.get(CP.brand, 0))


def holds_one_speed(CP):
  return CP.carFingerprint in CC_ONLY_CAR and not CP.openpilotLongitudinalControl


def is_pedal_missing(CP, params):
  # A GM with ACC only uses its pedal to pull away from a stop
  if CP.brand == "gm" and CP.carFingerprint not in CC_ONLY_CAR:
    return False

  if CP.brand == "toyota" and not CP.openpilotLongitudinalControl:
    return False

  return not has_pedal(CP) and params.get("PedalCar") == CP.carFingerprint.removesuffix("_MODIFIED")


def remember_pedal(CP, params):
  if has_pedal(CP):
    params.put("PedalCar", CP.carFingerprint.removesuffix("_MODIFIED"), block=True)
    params.remove("Offroad_PedalMissing")


def remove_hidden_branches(branches, params):
  if not params.get_bool("IsTestedBranch"):
    return branches

  return [branch for branch in branches if branch.startswith("FrogPilot") and not branch.startswith(frogpilot_variables.HIDDEN_BRANCH_PREFIXES)]
