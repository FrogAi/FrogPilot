import os

os.environ["RAYLIB_BACKEND"] = "headless"

from openpilot.selfdrive.ui.layouts import main
from openpilot.selfdrive.ui.ui_state import device, ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.widgets.confirm_dialog import alert_dialog

from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestMainLayout(WindowTestCase):
  def test_timeout(self, mocker):
    mocker.patch.object(gui_app, "_nav_stack", [])

    layout = main.MainLayout()
    dialog = alert_dialog("")

    for started, shown in ((False, dialog), (True, layout)):
      mocker.patch.object(ui_state, "started", started)
      gui_app._nav_stack = [layout, dialog]

      device._interaction_time = 0.0
      device._prev_timed_out = False
      device._update_wakefulness()

      assert gui_app.get_active_widget() == shown, started
