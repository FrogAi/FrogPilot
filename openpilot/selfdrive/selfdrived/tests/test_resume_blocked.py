from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

EventName = log.OnroadEvent.EventName


class TestResumeBlocked(OpenpilotTestCase):
  def blocked(self, brand, v_cruise):
    selfdrived = SelfdriveD(car.CarParams(brand=brand, pcmCruise=False).as_reader())
    selfdrived.initialized = True
    CS = car.CarState(vCruise=v_cruise, buttonEvents=[car.CarState.ButtonEvent(type="resumeCruise", pressed=False)])
    selfdrived.update_events(CS.as_reader())
    return EventName.resumeBlocked in selfdrived.events.names

  def test_resume_with_no_set_speed(self):
    assert self.blocked("gm", V_CRUISE_UNSET)
    assert not self.blocked("volkswagen", V_CRUISE_UNSET)

  def test_resume_with_a_set_speed(self):
    for brand in ("gm", "volkswagen"):
      assert not self.blocked(brand, 60 * CV.MPH_TO_KPH)
