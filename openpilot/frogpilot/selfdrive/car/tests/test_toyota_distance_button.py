from opendbc.car import structs
from opendbc.car.toyota.values import CAR
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.frogpilot.selfdrive.car.tests.test_toyota_add_ons import add_on_params

ButtonType = structs.CarState.ButtonEvent.Type


class TestToyotaDistanceButton(OpenpilotTestCase):
  # No recorded drive shows a Wildlander sending the message
  @parameterized.expand([
    (CAR.TOYOTA_RAV4_PRIME, [(ButtonType.gapAdjustCruise, True), (ButtonType.gapAdjustCruise, False)]),
    (CAR.TOYOTA_WILDLANDER, []),
  ])
  def test_press(self, candidate, button_events):
    car = SimulatedCar(add_on_params(candidate))

    events = []
    for pressed in (0, 1, 1, 0, 0):
      CS = car.CI.update([(car.nanos, [car.packer.make_can_msg("PCM_CRUISE_4", 0, {"DISTANCE": pressed})])])

      events += [(event.type, event.pressed) for event in CS.buttonEvents]

    assert events == button_events
