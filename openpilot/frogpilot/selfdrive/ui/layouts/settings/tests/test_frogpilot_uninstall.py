import os

os.environ["RAYLIB_BACKEND"] = "headless"

from openpilot.common.params import Params
from openpilot.selfdrive.ui.layouts.settings import software
from openpilot.selfdrive.ui.ui_state import UIState
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.frogpilot.common import frogpilot_paths
from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_uninstall
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase, new_ui_state


def press(text):
  dialog = gui_app.get_active_widget()

  button, = [button for button in (dialog._cancel_button, dialog._confirm_button) if button._label._text == text]
  button._handle_mouse_release(MousePos(0, 0))


class TestFrogPilotUninstall(WindowTestCase):
  def test_choices(self, mocker):
    params = Params()

    ui_state = new_ui_state(mocker)
    mocker.patch.object(frogpilot_uninstall, "ui_state", ui_state)
    mocker.patch.object(gui_app, "_nav_stack", [])
    mocker.patch.object(software, "ui_state", ui_state)

    layout = software.SoftwareLayout()
    gui_app.push_widget(layout)

    for choice, engaged, uninstalls, username in (
      ("Erase", False, True, None),
      ("Erase", True, False, "old"),
      ("Keep", False, True, "new"),
    ):
      Params(frogpilot_paths.settings_copy_dir()).put("GithubUsername", "old", block=True)
      params.put("GithubUsername", "new", block=True)
      params.remove("DoUninstall")

      mocker.patch.object(UIState, "engaged", False)
      layout._on_uninstall()
      press("Uninstall")

      assert not params.get_bool("DoUninstall"), (choice, engaged)

      mocker.patch.object(UIState, "engaged", engaged)
      press(choice)

      assert params.get_bool("DoUninstall") == uninstalls, (choice, engaged)
      assert Params(frogpilot_paths.settings_copy_dir()).get("GithubUsername") == username, (choice, engaged)
