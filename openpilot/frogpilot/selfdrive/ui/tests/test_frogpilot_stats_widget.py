import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.test import Mocker
from openpilot.selfdrive.ui.layouts.home import HomeLayout
from openpilot.selfdrive.ui.ui_state import device, ui_state
from openpilot.system.ui.lib.application import gui_app

from openpilot.frogpilot.selfdrive.ui.lib import frogpilot_drive_stats
from openpilot.frogpilot.selfdrive.ui.widgets.frogpilot_stats_widget import FrogPilotStatsWidget
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestFrogPilotStatsWidget(WindowTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)

    self.draw_text = mocker.patch.object(rl, "draw_text_ex")
    self.thread = mocker.patch.object(frogpilot_drive_stats.threading, "Thread")

  def texts(self, widget):
    self.draw_text.reset_mock()
    widget.render(rl.Rectangle(0, 0, 1005, 895))

    return [call.args[1] for call in self.draw_text.call_args_list]

  def test_fetch_when_viewed(self, mocker):
    mocker.patch.object(ui_state.sm, "data", {**ui_state.sm.data, "deviceState": log.DeviceState.new_message(networkType="wifi")})
    mocker.patch.object(frogpilot_drive_stats, "system_time_valid", return_value=True)

    home = HomeLayout()

    def count_fetches():
      home.last_refresh = 0
      home.render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))

      return self.thread.call_count

    assert count_fetches() == 1

    home.show_event()

    assert count_fetches() == 2

    device._interaction_time = 0.0
    device._prev_timed_out = False
    device._update_wakefulness()

    assert count_fetches() == 3
    assert count_fetches() == 3

  def test_texts(self, mocker):
    Params().put("FrogPilotStats", {"FrogPilotDrives": 412, "FrogPilotMeters": 160934, "FrogPilotSeconds": 7200}, block=True)

    widget = FrogPilotStatsWidget()

    assert self.texts(widget) == ["ALL TIME", "--", "Drives", "--", "Miles", "--", "Hours", "PAST WEEK", "--", "Drives", "--", "Miles", "--", "Hours",
                                  "FROGPILOT", "412", "Drives", "100", "Miles", "2", "Hours"]

    mocker.patch.object(ui_state, "is_metric", True)

    assert {"161", "KM"} <= set(self.texts(widget))
