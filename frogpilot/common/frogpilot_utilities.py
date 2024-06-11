from openpilot.selfdrive.car.gm.values import CC_ONLY_CAR
from openpilot.selfdrive.car.hyundai.values import TACO_TORQUE_HACK_CARS
from panda import Panda

from openpilot.frogpilot.common import frogpilot_variables


def apply_taco_torque_hack(CI, params):
  settings = frogpilot_variables.FrogPilotSettings(params)
  settings.CP = CI.CP

  if not settings.get_value("TacoTorqueHack"):
    return CI

  CI.CP.carFingerprint = TACO_TORQUE_HACK_CARS[CI.CP.carFingerprint.removesuffix("_MODIFIED")]
  CI.CP.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CANFD_TACO_TORQUE_HACK

  return type(CI)(CI.CP, type(CI.CC), type(CI.CS))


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
