import os

from openpilot.cereal import log
from openpilot.system.loggerd import uploader
from openpilot.system.loggerd.tests.loggerd_tests_common import UploaderTestCase


class TestPauseUploads(UploaderTestCase):
  def test_send(self, mocker):
    uploader.force_wifi = False

    exit_event = mocker.Mock()
    sm = mocker.patch.object(uploader.messaging, "SubMaster").return_value

    self.params.put_bool("DeviceManagement", False, block=True)

    def run_passes():
      for no_uploads, only_while_driving, is_offroad, network, is_sent in (
        (False, True, False, "cell4G", True),
        (True, False, True, "wifi", False),
        (True, True, False, "wifi", False),
        (True, True, True, "cell4G", False),
        (True, True, True, "ethernet", True),
        (True, True, True, "wifi", True),
      ):
        path = self.make_file_with_data(self.seg_dir, "qlog.zst", upload_xattr=b"0")

        self.params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
        self.params.put_bool("IsOffroad", is_offroad, block=True)
        self.params.put_bool("NoUploads", no_uploads, block=True)
        sm.__getitem__.return_value = log.DeviceState.new_message(networkType=network)

        yield False

        sent = os.getxattr(path, uploader.UPLOAD_ATTR_NAME) == uploader.UPLOAD_ATTR_VALUE
        assert sent == is_sent, (no_uploads, only_while_driving, is_offroad, network)

      yield True

    # One run, so each change has to work without a restart
    exit_event.is_set.side_effect = run_passes()

    uploader.main(exit_event)
