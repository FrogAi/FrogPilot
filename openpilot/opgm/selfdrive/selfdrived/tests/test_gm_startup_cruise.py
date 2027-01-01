from opendbc.car.gm.values import CAR
from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.events import ET, Events
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params


class TestGMCruiseOff(OpenpilotTestCase):
  def test_alert_text(self):
    events = Events()
    events.add(log.OnroadEvent.EventName.wrongCarMode)

    (alert,) = events.create_alerts([ET.NO_ENTRY], [gm_params(CAR.CHEVROLET_BOLT_CC), car.CarState(), None, False, 0, 0])

    assert "Press Cruise On/Off, Then Press SET" in (alert.alert_text_1, alert.alert_text_2)


class TestGMStartupCruise(OpenpilotTestCase):
  def test_cruise_on_at_startup(self):
    cruise_on = car.CarState(canValid=True, cruiseState=car.CarState.CruiseState(available=True, enabled=True)).as_reader()

    for candidate, alerts in ((CAR.CHEVROLET_BOLT_CC, False), (CAR.CHEVROLET_BOLT_EUV, True)):
      selfdrived = SelfdriveD(gm_params(candidate))
      selfdrived.CS_prev = cruise_on
      selfdrived.initialized = True

      selfdrived.update_events(cruise_on)

      canceled = log.OnroadEvent.EventName.startupCruiseCanceled in selfdrived.events.names
      assert canceled == alerts, candidate
