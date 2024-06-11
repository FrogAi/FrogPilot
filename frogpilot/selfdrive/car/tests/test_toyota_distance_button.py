from cereal import car
from openpilot.selfdrive.car.toyota.values import CAR

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.frogpilot.selfdrive.car.tests.test_toyota_add_ons import add_on_params

ButtonType = car.CarState.ButtonEvent.Type


class TestToyotaDistanceButton:
  def test_press(self, mocker):
    toyota = SimulatedCar(add_on_params(mocker, CAR.TOYOTA_RAV4_PRIME))

    events = []
    for pressed in (0, 1, 1, 0, 0):
      toyota.set_signals("PCM_CRUISE_4", DISTANCE=pressed)

      events += [(event.type, event.pressed) for event in toyota.read().buttonEvents]

    assert events == [(ButtonType.gapAdjustCruise, True), (ButtonType.gapAdjustCruise, False)]
