import os

os.environ["RAYLIB_BACKEND"] = "headless"

from openpilot.selfdrive.ui.layouts.settings import settings
from openpilot.selfdrive.ui.mici.layouts.settings import settings as mici_settings
from openpilot.selfdrive.ui.mici.layouts.settings.network import network_layout

from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestSettings(WindowTestCase):
  def test_close(self, mocker):
    mocker.patch.object(network_layout, "WifiManager")
    mocker.patch.object(settings, "WifiManager").return_value.ipv4_address = ""

    for module in (mici_settings, settings):
      ui_state = mocker.patch.object(module, "ui_state")

      module.SettingsLayout().hide_event()

      assert ui_state.request_toggles_update.called, module.__name__
