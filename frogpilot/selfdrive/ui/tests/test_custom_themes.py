import json
import numpy as np
import pytest

import cereal.messaging as messaging

from cereal import car
from openpilot.selfdrive.ui import soundd

AudibleAlert = car.CarControl.HUDControl.AudibleAlert


class TestSoundd:
  def test_setting(self, mocker):
    settings = [None, True, False]
    themed = []

    mocker.patch.dict("sys.modules", {"sounddevice": mocker.MagicMock()})

    player = soundd.Soundd()

    stock_sounds = dict(player.loaded_sounds)

    pm = messaging.PubMaster(["frogpilotToggles"])

    def next_pass():
      themed.append({sound for sound in stock_sounds if not np.array_equal(player.loaded_sounds[sound], stock_sounds[sound])})

      if len(themed) == len(settings):
        raise StopIteration

      msg = messaging.new_message("frogpilotToggles")
      msg.frogpilotToggles.toggles = json.dumps({"custom_themes": settings[len(themed)]})

      pm.send("frogpilotToggles", msg)

    mocker.patch.object(soundd, "Ratekeeper").return_value.keep_time.side_effect = next_pass

    with pytest.raises(StopIteration):
      player.soundd_thread()

    assert themed == [set(), {AudibleAlert.disengage, AudibleAlert.engage}, set()]
