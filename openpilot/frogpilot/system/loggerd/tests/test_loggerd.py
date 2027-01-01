import os

from openpilot.common.hardware.hw import Paths
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.loggerd.xattr_cache import getxattr
from openpilot.system.manager.process_config import managed_processes

from openpilot.frogpilot.system.loggerd import frogpilot_uploader


class TestSharedSegments(OpenpilotTestCase):
  def test_mark(self):
    params = Params()

    for answer, no_uploads, only_while_driving, mark in ((None, False, False, None), (False, False, False, None), (True, False, False, b"1"),
                                                         (True, True, False, None), (True, True, True, b"1")):
      if answer is not None:
        params.put_bool("ShareFrogPilotData", answer, block=True)

      params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)

      params.remove("CurrentRoute")
      managed_processes["loggerd"].start()
      route = params.get("CurrentRoute", block=True)
      managed_processes["loggerd"].stop()

      assert getxattr(os.path.join(Paths.log_root(), f"{route}--0"), frogpilot_uploader.SHARE_ATTR_NAME) == mark, (answer, no_uploads, only_while_driving)
