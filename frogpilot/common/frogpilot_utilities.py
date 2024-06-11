from openpilot.selfdrive.car.gm.values import CC_ONLY_CAR

from openpilot.frogpilot.common import frogpilot_variables


def holds_one_speed(CP):
  return CP.carFingerprint in CC_ONLY_CAR and not CP.openpilotLongitudinalControl
