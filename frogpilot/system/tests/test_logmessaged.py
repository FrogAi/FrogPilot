import itertools
import json
import pytest

from pathlib import Path

from openpilot.common.params import Params
from openpilot.system import logmessaged
from openpilot.system.hardware.hw import Paths


class TestLogmessaged:
  def test_pause_drive_recording(self, mocker):
    params = Params()

    def lines():
      for paused, text in ((False, "before"), (True, "paused"), (False, "after")):
        params.put_bool("NoLogging", paused)

        yield [b"\x28", json.dumps({"msg": text}).encode()]

      raise KeyboardInterrupt

    context = mocker.patch.object(logmessaged.zmq, "Context")
    context.instance.return_value.socket.return_value.recv_multipart.side_effect = lines()

    # A second between lines
    mocker.patch.object(logmessaged, "time").monotonic.side_effect = itertools.count(1)

    with pytest.raises(KeyboardInterrupt):
      logmessaged.main()

    logs = "".join(path.read_text() for path in Path(Paths.swaglog_root()).iterdir())

    assert [text for text in ("before", "paused", "after") if text in logs] == ["before", "after"]
