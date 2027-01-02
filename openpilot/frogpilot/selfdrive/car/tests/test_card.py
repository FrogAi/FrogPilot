import json

import openpilot.cereal.messaging as messaging

from opendbc.car.car_helpers import interfaces
from opendbc.car.toyota.values import CAR
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car


class TestFrogPilotCard(OpenpilotTestCase):
  def test_setting_change(self, mocker):
    Params().put_bool("OpenpilotEnabledToggle", True, block=True)

    pm = messaging.PubMaster(["carControl", "frogpilotToggles", "onroadEvents"])

    CarInterface = interfaces[CAR.TOYOTA_COROLLA_TSS2]

    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_COROLLA_TSS2)

    card = Car(CI=CarInterface(CP), RI=CarInterface.RadarInterface(CP))

    update = mocker.patch.object(card.CI.CC, "update", wraps=card.CI.CC.update)

    for reverse_cruise_increase in (True, False):
      msg = messaging.new_message("frogpilotToggles", valid=True)
      msg.frogpilotToggles.toggles = json.dumps({"lock_doors": False, "reverse_cruise_increase": reverse_cruise_increase, "unlock_doors": False})

      # The first settings come before openpilot is ready
      pm.send("frogpilotToggles", msg)

      card.step()

      pm.send("carControl", messaging.new_message("carControl"))
      pm.send("onroadEvents", messaging.new_message("onroadEvents", 0))

      card.step()

      assert update.call_args.args[-1].reverse_cruise_increase == reverse_cruise_increase, reverse_cruise_increase
