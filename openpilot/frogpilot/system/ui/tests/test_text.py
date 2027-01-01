import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl
import subprocess
import sys

from openpilot.common.hardware import HARDWARE
from openpilot.system.ui import text
from openpilot.system.ui.lib.application import MouseEvent, MousePos, gui_app

from openpilot.frogpilot.system.updated import frogpilot_restore
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestRestoreButton(WindowTestCase):
  def test_not_built(self):
    subprocess.check_call([sys.executable, "-c", 'import sys; sys.modules["openpilot.common.params"] = None; import openpilot.system.ui.text'])

  def test_tap(self, mocker):
    mocker.patch.object(gui_app, "request_close")
    mocker.patch.object(text, "PC", False)

    for available, expected in ((False, []), (True, ["restore", "reboot"])):
      steps = []

      mocker.patch.object(HARDWARE, "reboot", side_effect=lambda steps=steps: steps.append("reboot"))
      mocker.patch.object(frogpilot_restore, "is_available", return_value=available)
      mocker.patch.object(frogpilot_restore, "restore", side_effect=lambda steps=steps: steps.append("restore"))

      window = text.TextWindow("")

      for pressed in (None, True, False):
        rect = window._restore_button.rect

        gui_app._mouse_events = []
        if pressed is not None:
          gui_app._mouse_events.append(MouseEvent(left_down=pressed, left_pressed=pressed, left_released=not pressed,
                                                  pos=MousePos(rect.x + rect.width / 2, rect.y + rect.height / 2), slot=0, t=0.0))

        window.render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))

      assert steps == expected, available
