import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from collections import defaultdict

from openpilot.common.params import Params
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.selfdrive.ui.mici.layouts.main import MiciMainLayout
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.frogpilot.selfdrive.ui.mici.layouts.frogpilot_offroad_alerts import FrogPilotMiciOffroadAlerts
from openpilot.frogpilot.selfdrive.ui.mici.layouts.frogpilot_uninstall import FrogPilotKeepSettingsPage
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase

SCREEN = rl.Rectangle(0, 0, 536, 240)


class TestExcessiveActuationNoticeMici(WindowTestCase):
  def test_uninstall(self, mocker):
    mocker.patch.object(gui_app, "_nav_stack", [])

    alerts = FrogPilotMiciOffroadAlerts()
    gui_app.push_widget(alerts)

    next(item for item in alerts.alert_items if item.alert_data.key == "Offroad_ExcessiveActuation")._handle_mouse_release(MousePos(0, 0))

    slider_page = gui_app.get_active_widget()
    slider_page._on_confirm()

    while slider_page.is_dismissing:
      slider_page.render(SCREEN)

    assert isinstance(gui_app.get_active_widget(), FrogPilotKeepSettingsPage)
    assert not Params().get_bool("DoUninstall")


class TestPedalMissingNoticeMici(WindowTestCase):
  def test_answer(self, mocker):
    params = Params()
    params.put("PedalCar", "HONDA_CIVIC", block=True)

    set_offroad_alert("Offroad_PedalMissing", True)

    alerts = MiciMainLayout()._alerts_layout
    alerts._refresh(defaultdict(lambda: None, {"Offroad_PedalMissing": params.get("Offroad_PedalMissing")}))

    push_widget = mocker.patch.object(gui_app, "push_widget")
    next(item for item in alerts.alert_items if item.is_visible)._handle_mouse_release(MousePos(0, 0))
    push_widget.call_args.args[0]._confirm_callback()

    assert not any(item.is_visible for item in alerts.alert_items)
    assert params.get("PedalCar") is None
