import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.selfdrive.ui.mici.layouts.settings.device import device_layout
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.frogpilot.selfdrive.ui.mici.layouts.frogpilot_onboarding import FrogPilotShareDataDescription
from openpilot.frogpilot.selfdrive.ui.mici.widgets.frogpilot_pause_uploads_toggle import FrogPilotPauseUploadsToggle
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase, new_ui_state

SCREEN = rl.Rectangle(0, 0, 5000, 240)


class TestDeviceIdMici(WindowTestCase):
  def test_sign_up(self, mocker):
    mocker.patch.object(device_layout, "ui_state", new_ui_state(mocker))
    draw_text = mocker.patch.object(rl, "draw_text_ex")

    layout = device_layout.DeviceLayoutMici()
    layout.show_event()
    layout.render(SCREEN)

    assert "FrogPilot Device ID" not in {call.args[1] for call in draw_text.call_args_list}

    Params().put("FrogPilotDongleId", "0123456789abcdef", block=True)
    layout.show_event()
    layout.render(SCREEN)

    assert {"0123 4567 89ab cdef", "FrogPilot Device ID"} <= {call.args[1] for call in draw_text.call_args_list}


class TestPauseUploadsMici(WindowTestCase):
  def test_choices(self, mocker):
    params = Params()

    mocker.patch.object(device_layout, "ui_state", new_ui_state(mocker))

    layout = device_layout.DeviceLayoutMici()
    toggle = next(item for item in layout._scroller.items if isinstance(item, FrogPilotPauseUploadsToggle))

    # NoUploads and DisableOnroadUploads as saved, the choice they show as, and what one tap to the next choice saves
    for saved, choice, picked in (
      ((False, False), "Off", (True, False)),
      ((False, True), "Off", (True, False)),
      ((True, False), "On", (True, True)),
      ((True, True), "Only While Driving", (False, False)),
    ):
      params.put_bool("NoUploads", saved[0], block=True)
      params.put_bool("DisableOnroadUploads", saved[1], block=True)
      layout.show_event()

      assert toggle.get_value() == choice, saved

      toggle._handle_mouse_release(MousePos(0, 0))

      assert (params.get_bool("NoUploads"), params.get_bool("DisableOnroadUploads")) == picked, saved


class TestShareDataMici(WindowTestCase):
  def test_testing_branch(self, mocker):
    params = Params()
    params.put_bool("ShareFrogPilotData", False, block=True)

    mocker.patch.object(device_layout, "ui_state", new_ui_state(mocker))

    layout = device_layout.DeviceLayoutMici()

    for branch, shown, tapped, saved, description_opened in (("FrogPilot-Testing", True, True, False, True), ("FrogPilot-Staging", False, True, True, False)):
      mocker.patch.object(gui_app, "_nav_stack", [layout])
      params.put("GitBranch", branch, block=True)
      layout.show_event()

      assert layout._share_data_toggle._checked == shown, branch

      layout._share_data_toggle._handle_mouse_release(MousePos(0, 0))

      assert isinstance(gui_app.get_active_widget(), FrogPilotShareDataDescription) == description_opened, branch
      assert layout._share_data_toggle._checked == tapped, branch
      assert params.get("ShareFrogPilotData") == saved, branch
