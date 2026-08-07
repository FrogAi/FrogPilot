from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.parameterized import parameterized
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

EventName = log.OnroadEvent.EventName


class TestSelfdrived(OpenpilotTestCase):
  @parameterized.expand([
    # key, openpilot turned on, dashcamOnly, alerts
    (False, True, False, [EventName.startupNoSecOcKey]),
    (False, False, False, [EventName.dashcamMode]),
    (False, True, True, [EventName.dashcamMode]),
    (True, True, False, []),
  ])
  def test_secoc_alerts(self, key, openpilot_enabled, dashcam_only, alerts):
    Params().put_bool("OpenpilotEnabledToggle", openpilot_enabled, block=True)

    CP = car.CarParams(brand="toyota", dashcamOnly=dashcam_only, passive=len(alerts) > 0, secOcKeyAvailable=key, secOcRequired=True)
    assert SelfdriveD(CP.as_reader()).events.names == alerts
