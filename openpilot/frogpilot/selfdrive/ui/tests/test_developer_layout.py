import os

os.environ["RAYLIB_BACKEND"] = "headless"

from types import SimpleNamespace

from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.selfdrive.ui.layouts.settings import developer
from openpilot.selfdrive.ui.mici.layouts.settings import developer as mici_developer

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase, new_ui_state


class TestDeveloperLayout(WindowTestCase):
  def test_level(self, mocker):
    Params().put_bool("IsReleaseBranch", True, block=True)
    Params().put_bool("JoystickDebugMode", True, block=True)

    ui_state = new_ui_state(mocker)

    for module, layout_class, always_shown in ((developer, developer.DeveloperLayout, ()),
                                               (mici_developer, mici_developer.DeveloperLayoutMici, ("_ssh_keys_btn", "_ssh_toggle"))):
      mocker.patch.object(module, "ui_state", ui_state)

      layout = layout_class()

      rows = set(layout._scroller._items)

      for tuning_level, shown in (
        ("DEVELOPER", rows - {layout._alpha_long_toggle}),
        ("ADVANCED", {layout._joystick_toggle, *[getattr(layout, name) for name in always_shown]}),
      ):
        ui_state.frogpilot_toggles = SimpleNamespace(tuning_level=frogpilot_variables.TUNING_LEVELS[tuning_level])

        layout.show_event()
        layout._update_toggles()

        assert {row for row in rows if row.is_visible} == shown, (module.__name__, tuning_level)

  def test_release_branch(self, mocker):
    Params().put_bool("IsReleaseBranch", True, block=True)

    ui_state = new_ui_state(mocker)
    ui_state.CP = car.CarParams.new_message(alphaLongitudinalAvailable=True)

    for module, layout_class in ((developer, developer.DeveloperLayout), (mici_developer, mici_developer.DeveloperLayoutMici)):
      mocker.patch.object(module, "ui_state", ui_state)

      layout = layout_class()
      layout.show_event()

      assert layout._alpha_long_toggle.is_visible, module.__name__
