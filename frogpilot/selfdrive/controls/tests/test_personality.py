import cereal.messaging as messaging

from cereal import log
from openpilot.selfdrive.car.gm.carcontroller import CarController
from openpilot.selfdrive.car.gm.carstate import CarState
from openpilot.selfdrive.car.gm.interface import CarInterface
from openpilot.selfdrive.car.gm.values import CAR
from openpilot.selfdrive.controls.controlsd import Controls

from openpilot.opgm.selfdrive.controls.tests.test_gm_cruise import gm_params

Personality = log.LongitudinalPersonality

# A press counts once the button is let go
PRESS = {"pressed": False, "type": "gapAdjustCruise"}


class TestPersonality:
  def test_steps(self):
    pm = messaging.PubMaster(["carState", "frogpilotCarState"])

    controls = Controls(CI=CarInterface(gm_params(CAR.CHEVROLET_BOLT_EUV, experimental_long=True), CarController, CarState))
    controls.initialized = True

    for button_events, gap, personality in (
      ([PRESS], 0, Personality.aggressive),  # a car that reports no gap
      ([], 3, Personality.aggressive),  # the first gap a car reports
      ([PRESS], 3, Personality.aggressive),  # a press that only opens the car's own menu
      ([], 2, Personality.relaxed),  # the gap changes
    ):
      pm.send("carState", messaging.new_message(None, carState={"buttonEvents": button_events}))
      pm.send("frogpilotCarState", messaging.new_message(None, frogpilotCarState={"leadDistanceBars": gap}))

      controls.step()

      assert controls.personality == personality, (button_events, gap)
