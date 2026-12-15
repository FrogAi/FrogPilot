import os

os.environ["RAYLIB_BACKEND"] = "headless"

from collections import defaultdict

from openpilot.common.params import Params
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.selfdrive.ui.mici.layouts.offroad_alerts import MiciOffroadAlerts
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestGMOffroadAlertsMici(WindowTestCase):
  def test_dismiss_pedal_notice(self, mocker):
    params = Params()

    push_widget = mocker.patch.object(gui_app, "push_widget")

    set_offroad_alert("Offroad_PedalLong", True)

    alerts = MiciOffroadAlerts()
    alerts._refresh(defaultdict(lambda: None, {"Offroad_PedalLong": params.get("Offroad_PedalLong")}))

    assert alerts.active_alerts() == 1

    next(item for item in alerts.alert_items if item.is_visible)._handle_mouse_release(MousePos(0, 0))

    assert params.get("Offroad_PedalLong") is not None

    push_widget.call_args.args[0]._confirm_callback()

    assert alerts.active_alerts() == 0
    assert not any(item.is_visible for item in alerts.alert_items)
    assert params.get("Offroad_PedalLong") is None
    assert params.get_bool("PedalLongNoticeDismissed")
