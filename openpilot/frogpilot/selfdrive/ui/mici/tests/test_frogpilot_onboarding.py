import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.common.version import terms_version, training_version
from openpilot.selfdrive.ui.mici.layouts import main
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app

from openpilot.frogpilot.selfdrive.ui.mici.layouts.frogpilot_onboarding import FrogPilotShareDataPage
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestShareDataPageMici(WindowTestCase):
  def test_drive(self, mocker):
    params = Params()
    params.put("CompletedTrainingVersion", training_version, block=True)
    params.put("HasAcceptedTerms", terms_version, block=True)

    mocker.patch.object(gui_app, "_nav_stack", [])
    mocker.patch.object(ui_state, "params", params)

    layout = main.MiciMainLayout()
    assert isinstance(gui_app.get_active_widget(), FrogPilotShareDataPage)

    mocker.patch.object(ui_state, "started", True)
    layout._handle_transitions()
    mocker.patch.object(rl, "get_time", return_value=rl.get_time() + main.ONROAD_DELAY)
    layout._handle_transitions()

    assert gui_app.get_active_widget() == layout
    assert params.get("ShareFrogPilotData") is None

    mocker.patch.object(ui_state, "started", False)
    layout._handle_transitions()
    assert isinstance(gui_app.get_active_widget(), FrogPilotShareDataPage)
