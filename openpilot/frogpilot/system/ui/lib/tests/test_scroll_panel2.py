import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib import scroll_panel2
from openpilot.system.ui.lib.application import MouseEvent, MousePos


class TestScrollPanel(OpenpilotTestCase):
  def test_swipe_is_not_a_tap(self, mocker):
    gui_app = mocker.patch.object(scroll_panel2, "gui_app")

    for horizontal, end, tap in ((True, MousePos(0, 40), True), (True, MousePos(0, 41), False), (False, MousePos(40, 0), True)):
      for released in (True, False):
        panel = scroll_panel2.GuiScrollPanel2(horizontal)

        gui_app.mouse_events = [MouseEvent(MousePos(0, 0), 0, True, False, True, 0.0), MouseEvent(end, 0, False, released, not released, 0.1)]
        panel.update(rl.Rectangle(0, 0, 200, 200), 1000)

        assert panel.is_touch_valid() == tap, (horizontal, end, released)
