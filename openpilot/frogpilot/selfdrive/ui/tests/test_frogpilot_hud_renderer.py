import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from opendbc.car.gm.values import CAR
from openpilot.selfdrive.ui.mici.onroad import hud_renderer as mici_hud_renderer
from openpilot.selfdrive.ui.onroad import hud_renderer
from openpilot.selfdrive.ui.ui_state import UIStatus, ui_state
from openpilot.system.ui.lib.application import gui_app

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestFrogPilotHudRenderer(WindowTestCase):
  def test_set_speed_label(self, mocker):
    # The comma four shows the set speed for 2.5 seconds after a change, which starts out as time 0
    mocker.patch.object(rl, "get_time", return_value=1.)
    mocker.patch.object(ui_state, "status", UIStatus.ENGAGED)

    draw_text = mocker.patch.object(rl, "draw_text_ex")

    for module in (hud_renderer, mici_hud_renderer):
      renderer = module.HudRenderer()

      for case, CP, label in (("ACC", gm_params(CAR.CHEVROLET_BOLT_EUV), "MAX"),
                              ("openpilot controls the speed", gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True), "MAX"),
                              ("steering-only", gm_params(CAR.CHEVROLET_EQUINOX_CC), "SET")):
        mocker.patch.object(ui_state, "CP", CP)
        draw_text.reset_mock()

        renderer._draw_set_speed(rl.Rectangle(0, 0, gui_app.width, gui_app.height))

        labels = {call.args[1] for call in draw_text.call_args_list} & {"MAX", "SET"}
        assert labels == {label}, (module.__name__, case)
