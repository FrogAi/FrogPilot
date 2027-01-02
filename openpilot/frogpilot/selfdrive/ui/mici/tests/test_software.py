import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.selfdrive.ui.mici.layouts.settings import software
from openpilot.selfdrive.ui.mici.layouts.settings.device.device_layout import EngagedConfirmationButton
from openpilot.selfdrive.ui.mici.widgets.button import BigParamControl
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_uninstall
from openpilot.frogpilot.selfdrive.ui.mici.layouts.frogpilot_uninstall import FrogPilotKeepSettingsPage
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase, new_ui_state

SCREEN = rl.Rectangle(0, 0, 536, 240)


def find_switch(layout):
  switch, = [item for item in layout._scroller._items if isinstance(item, BigParamControl)]

  return switch


class TestMiciSoftware(WindowTestCase):
  def test_automatic_updates_switch(self, mocker):
    mocker.patch.object(software, "ui_state", new_ui_state(mocker))

    params = Params()
    params.put("GitBranch", "FrogPilot", block=True)

    layout = software.SoftwareLayoutMici()
    params.put_bool("AutomaticUpdates", True, block=True)
    layout.show_event()

    assert find_switch(layout).is_visible

    find_switch(layout)._handle_mouse_release(MousePos(0, 0))

    assert not params.get_bool("AutomaticUpdates")

    params.put("GitBranch", "FrogPilot-Testing", block=True)

    assert not find_switch(software.SoftwareLayoutMici()).is_visible

  def test_target_branch(self, mocker):
    mocker.patch.object(gui_app, "_nav_stack", [])
    mocker.patch.object(software, "ui_state", new_ui_state(mocker))

    params = Params()
    params.put("UpdaterAvailableBranches", "FrogPilot,FrogPilot-Vetting", block=True)
    params.put_bool("IsTestedBranch", True, block=True)

    button, = [item for item in software.SoftwareLayoutMici()._scroller._items if isinstance(item, software.TargetBranchButton)]

    assert button.is_visible

    button._handle_mouse_release(MousePos(0, 0))

    assert [item.text for item in gui_app.get_active_widget()._scroller._items] == ["FrogPilot"]

  def test_uninstall(self, mocker):
    mocker.patch.object(gui_app, "_nav_stack", [])
    mocker.patch.object(software, "ui_state", new_ui_state(mocker))
    uninstall = mocker.patch.object(frogpilot_uninstall, "uninstall")

    layout = software.SoftwareLayoutMici()
    gui_app.push_widget(layout)

    button, = [item for item in layout._scroller._items if isinstance(item, EngagedConfirmationButton)]
    button._handle_mouse_release(MousePos(0, 0))

    slider_page = gui_app.get_active_widget()
    slider_page._on_confirm()

    while gui_app.get_active_widget() == slider_page:
      slider_page.render(SCREEN)

    page = gui_app.get_active_widget()

    assert isinstance(page, FrogPilotKeepSettingsPage)
    assert not uninstall.called and not Params().get_bool("DoUninstall")

    choices = {}
    for choice_button in page._scroller._items[-1].widgets:
      choice_button._handle_mouse_release(MousePos(0, 0))

      gui_app.get_active_widget()._on_confirm()
      choices[gui_app.get_active_widget()._slider._label.text] = uninstall.call_args.args

      gui_app.pop_widget()

    assert choices == {"Erase": (False,), "Keep": (True,)}
