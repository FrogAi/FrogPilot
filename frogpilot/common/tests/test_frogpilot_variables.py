import pytest

from opendbc.car.car_helpers import interfaces
from opendbc.car.toyota.values import CAR as TOYOTA
from openpilot.common.params import Params

from openpilot.frogpilot.common import frogpilot_variables


@pytest.mark.parametrize("car_model, has_button", [(TOYOTA.TOYOTA_RAV4_PRIME, True), (TOYOTA.TOYOTA_SIENNA_4TH_GEN, True), (TOYOTA.TOYOTA_YARIS, False)])
def test_secoc_distance_button(car_model, has_button):
  Params().put("CarParamsPersistent", interfaces[car_model].get_non_essential_params(car_model).to_bytes())

  variables = frogpilot_variables.FrogPilotVariables()
  variables.update(started=False)

  assert variables.frogpilot_toggles.has_distance_button == has_button
