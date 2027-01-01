import os
import signal

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from opendbc.car.structs import car
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.mici.onroad.hud_renderer import WHEEL_GRAY, WHEEL_GREEN, WHEEL_ORANGE, WHEEL_WHITE, HudRenderer
from openpilot.selfdrive.ui.ui_state import UIStatus, ui_state
from openpilot.system.ui.lib.application import gui_app


class TestHudRenderer(OpenpilotTestCase):
  def test_wheel_color(self, mocker):
    # init_window's signal handlers would outlive the test and slow down later ones that stop a process
    mocker.patch.object(signal, "signal")
    gui_app.init_window("test")
    self.addCleanup(gui_app.close)

    draw_texture = mocker.patch.object(rl, "draw_texture_pro")
    get_time = mocker.patch.object(rl, "get_time", return_value=0.)
    mocker.patch.object(ui_state, "status")
    mocker.patch.object(ui_state.sm, "data", {**ui_state.sm.data, "carParams": car.CarParams.new_message(minSteerSpeed=3.)})
    mocker.patch.object(ui_state.sm, "frame", 0)

    # each case fades from the one before, and only the first two show any green on the way
    renderer = HudRenderer()
    for case, status, v_ego, warning, color, glow_alpha, green in (("steering", UIStatus.ENGAGED, 3.1, False, WHEEL_GREEN, 255, True),
                                                                   ("too slow", UIStatus.ENGAGED, 3., False, WHEEL_GRAY, 0, True),
                                                                   ("driver takes over", UIStatus.OVERRIDE, 3., False, WHEEL_WHITE, 0, False),
                                                                   ("driver lets go", UIStatus.ENGAGED, 3., False, WHEEL_GRAY, 0, False),
                                                                   ("steering, with an alert", UIStatus.ENGAGED, 3.1, True, WHEEL_ORANGE, 255, False),
                                                                   ("too slow again", UIStatus.ENGAGED, 3., False, WHEEL_GRAY, 0, False)):
      renderer.set_wheel_critical_icon(warning)
      ui_state.status = status
      ui_state.sm.data["carState"] = car.CarState.new_message(vEgo=v_ego)

      draw_texture.reset_mock()
      for _ in range(100):
        ui_state.sm.frame += 1
        get_time.return_value += 1 / gui_app.target_fps
        renderer.render_steering_wheel(rl.Rectangle(0, 0, gui_app.width, gui_app.height))

      colors = [call.args[-1] for call in draw_texture.call_args_list]
      wheel, glow = colors[-2:]
      assert (wheel.r, wheel.g, wheel.b) == (color.r, color.g, color.b), case
      self.assertAlmostEqual(glow.a, glow_alpha, delta=1, msg=case)
      assert any(c.g - c.r > WHEEL_GRAY.g - WHEEL_GRAY.r for c in colors[::2]) == green, case
