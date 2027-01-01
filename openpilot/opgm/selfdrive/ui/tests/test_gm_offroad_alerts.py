import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.selfdrive.ui.layouts.home import HomeLayout, HomeLayoutState
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestGMOffroadAlerts(WindowTestCase):
  def test_close_pedal_notice(self):
    params = Params()

    # The notice can also go away in the same refresh that brings the next alert
    for notice_stays in (True, False):
      set_offroad_alert("Offroad_PedalLong", True)
      set_offroad_alert("Offroad_UpdateFailed", False)

      home = HomeLayout()
      home.show_event()

      home.offroad_alert.dismiss_btn._handle_mouse_release(MousePos(0, 0))

      assert home.current_state == HomeLayoutState.HOME
      assert params.get("Offroad_PedalLong") is not None
      assert not params.get_bool("PedalLongNoticeDismissed")

      set_offroad_alert("Offroad_PedalLong", notice_stays)
      set_offroad_alert("Offroad_UpdateFailed", True)
      home.show_event()

      assert home.current_state == HomeLayoutState.ALERTS, notice_stays

  def test_dismiss_pedal_notice(self):
    params = Params()

    set_offroad_alert("Offroad_UpdateFailed", True)

    for pedal in (False, True):
      set_offroad_alert("Offroad_PedalLong", pedal)

      home = HomeLayout()
      home.show_event()

      assert home.current_state == HomeLayoutState.ALERTS, pedal
      assert home.offroad_alert.pedal_long_btn.is_visible == pedal, pedal

    home.render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))

    assert home.offroad_alert.pedal_long_btn.rect.width > 0

    home.offroad_alert.pedal_long_btn._handle_mouse_release(MousePos(0, 0))

    assert home.alert_count == 1
    assert home.current_state == HomeLayoutState.HOME
    assert params.get("Offroad_PedalLong") is None
    assert params.get_bool("PedalLongNoticeDismissed")

    set_offroad_alert("Offroad_Recalibration", True)
    home.show_event()

    assert home.current_state == HomeLayoutState.ALERTS
