from cereal import car
from openpilot.common.conversions import Conversions as CV
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.gm.values import CAR as GM
from openpilot.selfdrive.car.volkswagen.values import CAR as VOLKSWAGEN
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.controls.lib.drive_helpers import V_CRUISE_UNSET

EventName = car.CarEvent.EventName


class TestResumeBlocked:
  def blocked(self, candidate, v_cruise_kph):
    CarInterface, CarController, CarState = interfaces[candidate]
    CP = CarInterface.get_non_essential_params(candidate)
    CP.pcmCruise = False

    controls = Controls(CI=CarInterface(CP, CarController, CarState))
    controls.initialized = True
    controls.v_cruise_helper.v_cruise_kph = v_cruise_kph

    CS = car.CarState(buttonEvents=[car.CarState.ButtonEvent(type="resumeCruise", pressed=False)])
    controls.update_events(CS.as_reader())
    return EventName.resumeBlocked in controls.events.names

  def test_resume_with_no_set_speed(self):
    assert self.blocked(GM.CHEVROLET_VOLT, V_CRUISE_UNSET)
    assert not self.blocked(VOLKSWAGEN.VOLKSWAGEN_GOLF_MK7, V_CRUISE_UNSET)

  def test_resume_with_a_set_speed(self):
    for candidate in (GM.CHEVROLET_VOLT, VOLKSWAGEN.VOLKSWAGEN_GOLF_MK7):
      assert not self.blocked(candidate, 60 * CV.MPH_TO_KPH)
