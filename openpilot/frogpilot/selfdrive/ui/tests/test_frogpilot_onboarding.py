import os

os.environ["RAYLIB_BACKEND"] = "headless"

from openpilot.common.params import Params
from openpilot.common.version import terms_version, training_version
from openpilot.selfdrive.ui.layouts import main
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.frogpilot.selfdrive.ui.layouts.frogpilot_onboarding import FrogPilotShareDataPage
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestShareDataPage(WindowTestCase):
  def test_drive(self, mocker):
    params = Params()
    params.put("CompletedTrainingVersion", training_version, block=True)
    params.put("HasAcceptedTerms", terms_version, block=True)

    mocker.patch.object(gui_app, "_nav_stack", [])
    mocker.patch.object(ui_state, "params", params)

    layout = main.MainLayout()
    assert isinstance(gui_app.get_active_widget(), FrogPilotShareDataPage)

    mocker.patch.object(ui_state, "started", True)
    layout._handle_onroad_transition()
    assert gui_app.get_active_widget() == layout

    mocker.patch.object(ui_state, "started", False)
    layout._handle_onroad_transition()
    assert isinstance(gui_app.get_active_widget(), FrogPilotShareDataPage)

  def test_testing_branch(self, mocker):
    params = Params()
    params.put("CompletedTrainingVersion", training_version, block=True)
    params.put("GitBranch", "FrogPilot-Testing", block=True)
    params.put("HasAcceptedTerms", terms_version, block=True)

    mocker.patch.object(gui_app, "_nav_stack", [])
    mocker.patch.object(ui_state, "params", params)

    for answer in (None, False):
      if answer is not None:
        params.put_bool("ShareFrogPilotData", answer, block=True)

      params.put("SeenDescriptions", ["TuningLevel"], block=True)

      layout = main.MainLayout()
      [close_button] = gui_app.get_active_widget()._buttons

      request_toggles_update = mocker.patch.object(ui_state, "request_toggles_update")
      close_button._handle_mouse_release(MousePos(0, 0))

      assert request_toggles_update.called, answer
      assert gui_app.get_active_widget() == layout, answer
      assert "TuningLevel" in params.get("SeenDescriptions"), answer
      assert params.get("ShareFrogPilotData") is answer, answer

      layout = main.MainLayout()

      assert gui_app.get_active_widget() == layout, answer

    params.remove("SeenDescriptions")
    params.put_bool("ShareFrogPilotData", True, block=True)
    layout = main.MainLayout()

    assert gui_app.get_active_widget() == layout

    params.put("GitBranch", "FrogPilot-Staging", block=True)
    params.remove("ShareFrogPilotData")
    main.MainLayout()

    assert len(gui_app.get_active_widget()._buttons) == 2
