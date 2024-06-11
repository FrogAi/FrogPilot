import pytest
import time

import cereal.messaging as messaging

from openpilot.common.params import Params
from openpilot.system import timed


class TestTimed:
  def test_uploads_paused(self, mocker):
    params = Params()

    def update(sm, timeout):
      location = messaging.new_message("liveLocationKalman")
      location.liveLocationKalman.gpsOK = True
      location.liveLocationKalman.positionGeodetic.value = [1.25, 2.5, 0.]

      sm.update_msgs(time.monotonic(), [location.as_reader()])

    critical = mocker.patch.object(timed.cloudlog, "critical")
    mocker.patch.object(messaging, "PubMaster")
    mocker.patch.object(messaging.SubMaster, "update", autospec=True, side_effect=update)
    mocker.patch.object(timed, "TimezoneFinder").return_value.timezone_at.return_value = None
    mocker.patch.object(timed, "set_time")
    mocker.patch.object(timed, "time", wraps=time).sleep.side_effect = InterruptedError

    for no_uploads, only_while_driving, logged in ((False, False, True), (True, False, False), (True, True, True)):
      params.put_bool("DisableOnroadUploads", only_while_driving)
      params.put_bool("NoUploads", no_uploads)

      critical.reset_mock()

      with pytest.raises(InterruptedError):
        timed.main()

      assert critical.called == logged, (no_uploads, only_while_driving)
