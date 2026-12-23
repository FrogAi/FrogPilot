import pytest

import cereal.messaging as messaging
from openpilot.common.timeout import TimeoutException
import openpilot.selfdrive.test.process_replay.process_replay as pr


class TestProcessReplay:
  def test_crash_times_out(self, mocker):
    mocker.patch("selfdrive.car.card.main", side_effect=Exception)
    cfg = pr.get_process_config("card")
    cfg.timeout = 1
    with pytest.raises(TimeoutException):
      pr.replay_process(cfg, [messaging.new_message("carParams").as_reader()], disable_progress=True)  # no more messages, so only the fingerprinting waits
