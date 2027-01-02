import os
import signal

os.environ["RAYLIB_BACKEND"] = "headless"

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.mici.widgets.dialog import BigInputDialog
from openpilot.system.ui.lib.application import MouseEvent, MousePos, gui_app


class TestBigInputDialog(OpenpilotTestCase):
  def test_swipe_from_backspace(self, mocker):
    # init_window's signal handlers would outlive the test and slow down later ones that stop a process
    mocker.patch.object(signal, "signal")
    gui_app.init_window("test")
    self.addCleanup(gui_app.close)

    # a tap, a swipe that's too short to go back, and one that goes back
    for distance, text in ((0, "a"), (50, "ab"), (100, "ab")):
      dialog = BigInputDialog("", default_text="ab")
      for _ in range(60):
        dialog.render()

      x, y = gui_app.width - 30, 30
      for event in (MouseEvent(MousePos(x, y), 0, True, False, True, 0.0),
                    MouseEvent(MousePos(x, y + distance), 0, False, False, True, 0.0),
                    MouseEvent(MousePos(x, y + distance), 0, False, True, False, 0.0)):
        mocker.patch.object(gui_app, "_mouse_events", [event])
        mocker.patch.object(gui_app, "_last_mouse_event", event)
        dialog.render()
      assert dialog._keyboard.text() == text, distance
