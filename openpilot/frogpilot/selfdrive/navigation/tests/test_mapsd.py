import errno

import openpilot.cereal.messaging as messaging

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.navigation import mapsd


class TestMapsd(OpenpilotTestCase):
  def test_uploads_paused(self, mocker):
    params = Params()

    mocker.patch.object(mapsd, "RemoteTiles", side_effect=OSError(errno.EROFS, "Read-only file system", "/data/navigation/tiles/4096-512"))

    sm = messaging.SubMaster(["gpsLocation", "gpsLocationExternal", "navRoute"])

    for no_uploads, only_while_driving, named in ((False, False, True), (True, False, False), (True, True, True)):
      params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)

      daemon = mapsd.MapsD()
      daemon.tracker = mocker.MagicMock()

      with self.assertLogs(cloudlog) as logs:
        daemon.update(sm)

      assert ("4096-512" in logs.output[0]) == named, (no_uploads, only_while_driving)
