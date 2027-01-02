import os

os.environ["RAYLIB_BACKEND"] = "headless"

from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.selfdrive.ui.layouts.settings.firehose import FirehoseLayout
from openpilot.selfdrive.ui.mici.layouts.settings import firehose

from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase, new_ui_state


class TestFirehose(WindowTestCase):
  def test_uploads_paused(self, mocker):
    params = Params()

    ui_state = mocker.patch.object(firehose, "ui_state", new_ui_state(mocker))

    for no_uploads, only_while_driving, started, network, active in ((False, False, False, "wifi", True), (True, False, False, "wifi", False),
                                                                     (True, True, False, "cell4G", False), (True, True, False, "wifi", True),
                                                                     (True, True, True, "wifi", False)):
      params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)
      ui_state.sm = {"deviceState": log.DeviceState.new_message(networkType=network)}
      ui_state.started = started

      layout = FirehoseLayout()
      layout.show_event()

      assert (layout._get_status()[0] == "ACTIVE") == active, (no_uploads, only_while_driving, started, network)

      mici_layout = firehose.FirehoseLayout()
      mici_layout.show_event()
      mici_layout._update_state()

      assert mici_layout._status_card.active == active, (no_uploads, only_while_driving, started, network)
