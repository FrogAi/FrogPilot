import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.selfdrive.ui.layouts.home import HomeLayout
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.frogpilot.selfdrive.ui.widgets.frogpilot_offroad_alerts import FrogPilotOffroadAlert
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestPedalMissingNotice(WindowTestCase):
  def test_answer(self):
    params = Params()
    params.put("PedalCar", "HONDA_CIVIC", block=True)

    set_offroad_alert("Offroad_PedalMissing", True)

    home = HomeLayout()
    home.show_event()
    home.render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))

    assert home.offroad_alert._pedal_missing_btn.rect.width > 0

    home.offroad_alert._pedal_missing_btn._handle_mouse_release(MousePos(0, 0))

    assert home.alert_count == 0
    assert params.get("PedalCar") is None

  def test_other_buttons(self):
    offroad_alert = FrogPilotOffroadAlert()

    for alert, pedal_missing in (("Offroad_ExcessiveActuation", True), ("Offroad_UpdateFailed", False)):
      set_offroad_alert(alert, True)
      set_offroad_alert("Offroad_PedalMissing", pedal_missing)
      offroad_alert.refresh()

      assert not offroad_alert._pedal_missing_btn.is_visible, alert

      set_offroad_alert(alert, False)
