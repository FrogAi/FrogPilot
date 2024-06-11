import datetime

from openpilot.common.params import Params
from openpilot.system.updated import updated


class TestUpdater:
  def test_long_offline(self):
    params = Params()
    params.put("LastUpdateTime", (datetime.datetime.utcnow() - datetime.timedelta(days=365)).isoformat())
    params.put("UpdaterTargetBranch", "FrogPilot")

    updated.Updater().set_params(False, 1, None)

    assert params.get("Offroad_ConnectivityNeeded") is None
    assert params.get("Offroad_ConnectivityNeededPrompt") is None
