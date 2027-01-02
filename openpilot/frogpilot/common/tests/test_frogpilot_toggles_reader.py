import json

import openpilot.cereal.messaging as messaging

from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.common import frogpilot_toggles_reader


class TestFrogPilotTogglesReader(OpenpilotTestCase):
  def test_update(self):
    pm = messaging.PubMaster(["frogpilotToggles"])
    sm = messaging.SubMaster(["frogpilotToggles"])

    reader = frogpilot_toggles_reader.FrogPilotTogglesReader(sm)

    assert reader.update() is None

    for applies in (True, False):
      msg = messaging.new_message("frogpilotToggles", valid=True)
      msg.frogpilotToggles.toggles = json.dumps({"applies": {"SomeKey": applies}})

      pm.send("frogpilotToggles", msg)

      # No new message comes before the second read
      for _ in range(2):
        sm.update(0)

        assert reader.update().applies["SomeKey"] == applies
