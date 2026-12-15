from opendbc.car.gm.values import CC_ONLY_CAR

from openpilot.frogpilot.common import frogpilot_variables


def holds_one_speed(CP):
  return CP.carFingerprint in CC_ONLY_CAR and not CP.openpilotLongitudinalControl


def remove_hidden_branches(branches, params):
  if not params.get_bool("IsTestedBranch"):
    return branches

  return [branch for branch in branches if branch.startswith("FrogPilot") and not branch.startswith(frogpilot_variables.HIDDEN_BRANCH_PREFIXES)]
