import os

from openpilot.common.hardware.hw import Paths
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.common.version import ALWAYS_SHARING_BRANCHES, TESTED_BRANCHES
from openpilot.system.loggerd.xattr_cache import getxattr
from openpilot.system.manager.process_config import managed_processes

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.system.loggerd import frogpilot_uploader


class TestSharedSegments(OpenpilotTestCase):
  def test_mark(self):
    page_closed = [frogpilot_variables.SHARE_DATA_NOTICE_NAME]

    params = Params()

    for branch, answer, seen_descriptions, no_uploads, only_while_driving, marked in (
      ("FrogPilot-Staging", None, page_closed, False, False, False),
      ("FrogPilot-Staging", True, [], False, False, True),
      ("FrogPilot-Staging", True, [], True, False, False),
      ("FrogPilot-Staging", True, [], True, True, True),
      ("FrogPilot-Testing", None, [], False, False, False),
      ("FrogPilot-Testing", None, page_closed, False, False, True),
      ("FrogPilot-Testing", False, [], False, False, False),
      ("FrogPilot-Testing", False, page_closed, True, False, False),
      ("FrogPilot-Testing", True, [], False, False, True),
      ("FrogPilot-Testing", True, page_closed, False, False, True),
      *[(branch, False, page_closed, False, False, branch in ALWAYS_SHARING_BRANCHES) for branch in TESTED_BRANCHES],
    ):
      params.put("GitBranch", branch, block=True)
      params.put("SeenDescriptions", seen_descriptions, block=True)

      if answer is None:
        params.remove("ShareFrogPilotData")
      else:
        params.put_bool("ShareFrogPilotData", answer, block=True)

      params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)

      params.remove("CurrentRoute")
      managed_processes["loggerd"].start()
      route = params.get("CurrentRoute", block=True)
      managed_processes["loggerd"].stop()

      mark = getxattr(os.path.join(Paths.log_root(), f"{route}--0"), frogpilot_uploader.SHARE_ATTR_NAME)

      assert (mark is not None) == marked, (branch, answer, seen_descriptions, no_uploads, only_while_driving)
