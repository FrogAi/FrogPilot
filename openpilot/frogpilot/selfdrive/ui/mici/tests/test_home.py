import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.selfdrive.ui.mici.layouts import home
from openpilot.system.ui.lib.application import gui_app

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase, new_ui_state


class TestMiciHome(WindowTestCase):
  def test_second_line(self, mocker):
    params = Params()
    params.put("GitCommit", "0123456789", block=True)
    params.put("Version", "1.0.0", block=True)

    mocker.patch.object(home, "ui_state", new_ui_state(mocker))

    draw_text = mocker.patch.object(rl, "draw_text_ex")

    for branch, second_line in (
      ("FrogPilot-Development", f"0123456  {frogpilot_variables.DEFAULT_MODEL_NAME}"),
      ("FrogPilot-Staging", frogpilot_variables.DEFAULT_MODEL_NAME),
    ):
      params.put("GitBranch", branch, block=True)

      draw_text.reset_mock()
      home.MiciHomeLayout().render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))

      assert [call.args[1].strip() for call in draw_text.call_args_list][-2:] == [branch, second_line], branch
