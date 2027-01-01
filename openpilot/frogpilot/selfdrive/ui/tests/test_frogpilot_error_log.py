import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl
import time

from openpilot.common.test import Mocker
from openpilot.selfdrive.ui.layouts.settings import software
from openpilot.selfdrive.ui.mici.layouts.settings import software as mici_software
from openpilot.system.ui.lib.application import MouseEvent, MousePos, gui_app

from openpilot.frogpilot.common import frogpilot_crash_reports
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase, new_ui_state

SCREEN = rl.Rectangle(0, 0, 5000, 3000)


class TestFrogPilotErrorLog(WindowTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(gui_app, "_last_mouse_event", None)
    mocker.patch.object(gui_app, "_mouse_events", [])
    mocker.patch.object(gui_app, "_nav_stack", [])

    ui_state = new_ui_state(mocker)
    mocker.patch.object(mici_software, "ui_state", ui_state)
    mocker.patch.object(software, "system_time_valid", return_value=True)
    mocker.patch.object(software, "ui_state", ui_state)

    self.draw_text = mocker.patch.object(rl, "draw_text_ex")

  def open_error_log(self, layout):
    layout.render(SCREEN)

    row = layout._scroller._items[-1].rect
    position = MousePos(row.x + row.width - 100, row.y + row.height / 2)

    for pressed in (True, False):
      gui_app._last_mouse_event = MouseEvent(left_down=pressed, left_pressed=pressed, left_released=not pressed, pos=position, slot=0,
                                             t=time.monotonic())
      gui_app._mouse_events = [gui_app._last_mouse_event]
      layout.render(SCREEN)

    gui_app._mouse_events = []

    self.draw_text.reset_mock()
    gui_app._nav_stack.pop().render(SCREEN)

    return [call.args[1] for call in sorted(self.draw_text.call_args_list, key=lambda call: call.args[2].y)]

  def test_open(self):
    frames = [frogpilot_crash_reports.make_frame("plannerd.py", "<module>", 41), frogpilot_crash_reports.make_frame("a.cc", "vector<int>", 7)]
    exception = frogpilot_crash_reports.make_exception("ValueError", "No <answer>\nfor <b>", frames)

    layouts = [software.SoftwareLayout(), mici_software.SoftwareLayoutMici()]

    for layout in layouts:
      with self.subTest(layout=layout):
        assert self.open_error_log(layout)[0] == "There are no errors to show."

    for process, seconds in (("radard", 7200), ("plannerd", 300)):
      frogpilot_crash_reports.log_error("1.0.0 / 0123ab / FrogPilot", process, process, time.time() - seconds, exception)  # noqa: TID251

    for layout in layouts:
      with self.subTest(layout=layout):
        lines = ["1.0.0 / 0123ab / FrogPilot", "ValueError: No <answer> for <b>", "vector<int> (a.cc:7)", "<module> (plannerd.py:41)"]

        assert self.open_error_log(layout)[:10] == ["plannerd, 5 minutes ago", *lines, "radard, 2 hours ago", *lines]
