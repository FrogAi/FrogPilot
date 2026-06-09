import numpy as np

from cereal import car
from cereal import messaging
from cereal.messaging import SubMaster, PubMaster
from openpilot.selfdrive.ui.soundd import CONTROLS_TIMEOUT, SAMPLE_BUFFER, Soundd, check_controls_timeout_alert

import time

AudibleAlert = car.CarControl.HUDControl.AudibleAlert


class TestSoundd:
  def test_check_controls_timeout_alert(self):
    sm = SubMaster(['controlsState'])
    pm = PubMaster(['controlsState'])

    for _ in range(100):
      cs = messaging.new_message('controlsState')
      cs.controlsState.enabled = True

      pm.send("controlsState", cs)

      time.sleep(0.01)

      sm.update(0)

      assert not check_controls_timeout_alert(sm)

    for _ in range(CONTROLS_TIMEOUT * 110):
      sm.update(0)
      time.sleep(0.01)

    assert check_controls_timeout_alert(sm)

  def test_play_count(self):
    soundd = Soundd()
    soundd.current_volume = 1.

    for alert, repeats in ((AudibleAlert.engage, False), (AudibleAlert.warningImmediate, True)):
      soundd.update_alert(alert)

      sound = soundd.loaded_sounds[alert]
      played = np.concatenate([soundd.get_sound_data(SAMPLE_BUFFER) for _ in range(3 * len(sound) // SAMPLE_BUFFER)])

      expected = np.resize(sound, len(played))
      if not repeats:
        expected[len(sound):] = 0.

      assert np.array_equal(played, expected), alert

      soundd.update_alert(AudibleAlert.none)

      assert soundd.current_alert == AudibleAlert.none, alert

  # TODO: add test with micd for checking that soundd actually outputs sounds

