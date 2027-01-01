import openpilot.cereal.messaging as messaging

from opendbc.car.gm.values import CAR
from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params

Personality = log.LongitudinalPersonality

# A press counts once the button is let go
PRESS = {"pressed": False, "type": "gapAdjustCruise"}


class TestPersonality(OpenpilotTestCase):
  def test_steps(self):
    pm = messaging.PubMaster(["carState", "frogpilotCarState"])

    selfdrived = SelfdriveD(gm_params(CAR.CHEVROLET_BOLT_EUV, alpha_long=True))
    selfdrived.initialized = True

    for button_events, gap, personality in (
      ([PRESS], 0, Personality.aggressive),  # a car that reports no gap
      ([], 3, Personality.aggressive),  # the first gap a car reports
      ([PRESS], 3, Personality.aggressive),  # a press that only opens the car's own menu
      ([], 2, Personality.relaxed),  # the gap changes
    ):
      pm.send("carState", messaging.new_message(None, carState={"buttonEvents": button_events}))
      pm.send("frogpilotCarState", messaging.new_message(None, frogpilotCarState={"leadDistanceBars": gap}))

      selfdrived.step()

      assert selfdrived.personality == personality, (button_events, gap)
