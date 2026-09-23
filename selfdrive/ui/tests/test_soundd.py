import numpy as np
import pytest

from cereal import car
from cereal import messaging
from cereal.messaging import SubMaster, PubMaster
from openpilot.selfdrive.ui import soundd as soundd_module
from openpilot.selfdrive.ui.soundd import CONTROLS_TIMEOUT, CRITICAL_MAX, SAMPLE_BUFFER, Soundd, check_controls_timeout_alert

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

  @pytest.mark.parametrize("alert", [AudibleAlert.prompt, AudibleAlert.warningImmediate, AudibleAlert.warningSoft])
  def test_critical_ramp(self, alert, mocker):
    clock = mocker.patch.object(soundd_module, "time")
    clock.monotonic.return_value = 0.
    mocker.patch.dict("sys.modules", {"sounddevice": mocker.MagicMock()})

    cs = messaging.new_message('controlsState')
    cs.controlsState.alertSound = alert

    pm = PubMaster(['controlsState'])
    soundd = Soundd()
    soundd.current_volume = 0.25

    played = []

    # The alert is sent on the first pass, and each pass after it starts is 2 seconds later
    def next_pass():
      if soundd.current_alert == AudibleAlert.none:
        pm.send('controlsState', cs)
        return

      played.append((soundd.current_volume, soundd.current_sound))
      if len(played) == 5:
        raise StopIteration

      clock.monotonic.return_value += 2.

    mocker.patch.object(soundd_module, "Ratekeeper").return_value.keep_time.side_effect = next_pass

    with pytest.raises(StopIteration):
      soundd.soundd_thread()

    expected = [(0.25, alert)] * 5
    if alert != AudibleAlert.prompt:
      expected = [(0.25, alert), (0.625, alert), (1., alert), (1., alert), (1., CRITICAL_MAX)]

    assert played == expected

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

