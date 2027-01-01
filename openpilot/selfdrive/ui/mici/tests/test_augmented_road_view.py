import os
import signal

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.mici.onroad import alert_renderer
from openpilot.selfdrive.ui.mici.onroad.augmented_road_view import AugmentedRoadView
from openpilot.selfdrive.ui.onroad.alert_renderer import Alert, AlertSize, AlertStatus
from openpilot.selfdrive.ui.ui_state import UIState, ui_state
from openpilot.system.ui.lib.application import gui_app


class TestAugmentedRoadView(OpenpilotTestCase):
  def test_wheel_warning(self, mocker):
    # init_window's signal handlers would outlive the test and slow down later ones that stop a process
    mocker.patch.object(signal, "signal")
    gui_app.init_window("test")
    self.addCleanup(gui_app.close)

    get_alert = mocker.patch.object(alert_renderer, "get_alert")
    mocker.patch.object(ui_state, "started", True)

    view = AugmentedRoadView()
    for event, too_slow, warns in (("belowSteerSpeed", False, True), ("belowSteerSpeed", True, False), ("steerSaturated", True, True)):
      mocker.patch.object(UIState, "too_slow_to_steer", too_slow)
      get_alert.return_value = Alert(text1=event, size=AlertSize.small, status=AlertStatus.userPrompt, alert_type=f"{event}/warning")
      view.render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))
      assert view._hud_renderer._show_wheel_critical == warns, (event, too_slow)
