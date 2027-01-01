import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.test import Mocker
from openpilot.common.version import terms_version, training_version
from openpilot.selfdrive.ui.mici.layouts import main
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app

from openpilot.frogpilot.selfdrive.ui.lib import frogpilot_drive_stats
from openpilot.frogpilot.selfdrive.ui.lib.tests.test_frogpilot_drive_stats import ANSWER
from openpilot.frogpilot.selfdrive.ui.mici.layouts.frogpilot_stats import FrogPilotStatsLayout
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase

SCREEN = rl.Rectangle(0, 0, 536, 240)

SCROLL_FRAMES = 100


class TestFrogPilotStatsLayout(WindowTestCase):
  def setUp(self):
    super().setUp()

    self.thread = Mocker(self.addCleanup).patch.object(frogpilot_drive_stats, "threading").Thread

  def draw(self, layout, frames):
    for _ in range(frames):
      layout.render(SCREEN)

  def scroll_to(self, layout, page):
    layout._scroll_to(page)
    self.draw(layout, SCROLL_FRAMES)

  def test_fetch_when_opened(self, mocker):
    layout = main.MiciMainLayout()

    mocker.patch.object(ui_state.sm, "data", {**ui_state.sm.data, "deviceState": log.DeviceState.new_message(networkType="wifi")})
    mocker.patch.object(frogpilot_drive_stats, "system_time_valid", return_value=True)

    self.draw(layout, SCROLL_FRAMES)

    assert layout._home_layout.rect.x == 0
    assert self.thread.call_count == 0

    layout._scroller.scroll_panel.set_offset(-SCREEN.width / 2)
    self.draw(layout, 1)

    assert self.thread.call_count == 0

    self.scroll_to(layout, layout._stats_layout)
    self.scroll_to(layout, layout._home_layout)
    self.scroll_to(layout, layout._stats_layout)

    assert self.thread.call_count == 2

    layout._stats_layout._drive_stats.outdated = True
    self.draw(layout, 1)

    assert self.thread.call_count == 2

    mocker.patch.object(layout._scroller, "_get_scroll", side_effect=[0.75 * SCREEN.width, 0])
    self.draw(layout, 2)

    assert self.thread.call_count == 2

  def test_start_car(self, mocker):
    params = Params()
    params.put("CompletedTrainingVersion", training_version, block=True)
    params.put("HasAcceptedTerms", terms_version, block=True)
    params.put_bool("ShareFrogPilotData", False, block=True)

    mocker.patch.object(gui_app, "_nav_stack", [])
    mocker.patch.object(ui_state, "params", params)

    layout = main.MiciMainLayout()

    self.draw(layout, 1)
    self.scroll_to(layout, layout._stats_layout)

    mocker.patch.object(ui_state, "started", True)
    layout._handle_transitions()
    mocker.patch.object(rl, "get_time", return_value=rl.get_time() + main.ONROAD_DELAY)
    layout._handle_transitions()
    self.draw(layout, SCROLL_FRAMES)

    assert layout._car_onroad_layout.rect.x == 0

  def test_texts(self, mocker):
    Params().put("FrogPilotStats", {"FrogPilotDrives": 412, "FrogPilotMeters": 160934, "FrogPilotSeconds": 7200}, block=True)

    layout = FrogPilotStatsLayout()

    self.draw(layout, 1)

    draw_text = mocker.patch.object(rl, "draw_text_ex")

    layout._drive_stats.openpilot_stats = frogpilot_drive_stats.convert_openpilot_stats(ANSWER)
    self.draw(layout, 1)

    assert [call.args[1] for call in draw_text.call_args_list] == ["Drives", "Miles", "Hours", "ALL TIME", "1,871", "23,940", "774", "PAST WEEK", "19", "241",
                                                                   "8", "FROGPILOT", "412", "100", "2"]
