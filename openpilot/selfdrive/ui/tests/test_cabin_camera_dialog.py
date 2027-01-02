import os

from unittest.mock import MagicMock

os.environ["RAYLIB_BACKEND"] = "headless"

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.onroad.cabin_camera_dialog import CabinCameraDialog
from openpilot.selfdrive.ui.ui_state import device
from openpilot.system.ui.lib.application import gui_app


class TestCabinCameraDialog(OpenpilotTestCase):
  def test_timeout(self, mocker):
    home, settings = MagicMock(), MagicMock()
    mocker.patch.object(gui_app, "_nav_stack", [home])
    mocker.patch.object(gui_app, "texture")

    def time_out():
      mocker.patch.object(device, "_interaction_time", 0.0)
      mocker.patch.object(device, "_prev_timed_out", False)
      device._update_wakefulness()

    # left open, it closes
    gui_app.push_widget(CabinCameraDialog())
    time_out()
    assert gui_app._nav_stack == [home]

    # once the driver closed it, nothing else does
    gui_app.push_widget(CabinCameraDialog())
    gui_app.pop_widget()
    gui_app.push_widget(settings)
    time_out()
    assert gui_app._nav_stack == [home, settings]
