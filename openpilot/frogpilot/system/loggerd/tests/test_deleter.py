import os

from openpilot.common.hardware.hw import Paths
from openpilot.system.loggerd import deleter
from openpilot.system.loggerd.tests.loggerd_tests_common import UploaderTestCase
from openpilot.system.loggerd.xattr_cache import setxattr


class TestOldDrives(UploaderTestCase):
  def test_delete_order(self, mocker):
    media_dir = os.path.join(Paths.comma_home(), "media")
    os.environ["LOG_ROOT"] = os.path.join(media_dir, "realdata/")  # a device's path ends in a slash

    mocker.patch.object(deleter, "get_available_bytes", return_value=0)

    folders = []
    for folder, mark in (("realdata_HD/00000004--0ac3964c96--1", None), ("realdata_HD/00000004--0ac3964c96--2", None),
                         ("realdata_HD/00000004--0ac3964c96--10", None), ("realdata_HD/boot", None), ("realdata_konik/00000004--0ac3964c96--0", None),
                         ("realdata/00000004--0ac3964c96--0", None), ("realdata_HD/00000005--4c4e99b08b--0", "user.preserve"),
                         ("realdata_konik/00000005--4c4e99b08b--1", "user.preserve_route"), ("realdata/00000004--0ac3964c96--1", "user.preserve_route")):
      path = os.path.join(media_dir, folder)
      self.make_file_with_data(path, "rlog.zst", lock=not folder.startswith("realdata/"))
      folders.append(path)

      if mark is not None:
        setxattr(path, mark, b"1")

    assert [deleter.deleter_step() for _ in folders] == [(True, path) for path in folders]
