import datetime
import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.common.test import Mocker
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.selfdrive.ui.layouts import home
from openpilot.system.ui.lib.multilang import multilang

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.selfdrive.ui.layouts import frogpilot_home
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestFrogPilotHome(WindowTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)

    self.draw_text = mocker.patch.object(rl, "draw_text_ex")
    self.localtime = mocker.patch.object(frogpilot_home.time, "localtime", return_value=datetime.date(2026, 12, 31).timetuple())
    self.system_time_valid = mocker.patch.object(frogpilot_home, "system_time_valid", return_value=True)

    mocker.patch.object(frogpilot_home.time, "tzname", ("EST", "EDT"))
    mocker.patch.object(frogpilot_variables, "DEFAULT_MODEL_NAME", "Another Driving Model")

  def text_positions(self, layout):
    self.draw_text.reset_mock()
    layout.render(rl.Rectangle(300, 0, 1860, 1080))

    return {call.args[1]: call.args[2].x for call in self.draw_text.call_args_list}

  def test_line(self, mocker):
    Params().put("Version", "1.0", block=True)

    layout = home.HomeLayout()
    layout.show_event()

    assert {"Thursday, December 31", "FrogPilot v1.0 - Another Driving Model"} <= self.text_positions(layout).keys()

    mocker.patch.object(multilang, "_translations", {
      "Friday": "viernes",
      "January": "enero",
      "{weekday}, {month} {day}": "{weekday}, {day} de {month}",
    })

    self.localtime.return_value = datetime.date(2027, 1, 1).timetuple()
    layout.last_refresh -= home.REFRESH_INTERVAL

    assert "viernes, 1 de enero" in self.text_positions(layout)

  def test_room(self):
    params = Params()
    params.put("Version", "1.0", block=True)
    params.put_bool("UpdateAvailable", True, block=True)

    set_offroad_alert("Offroad_ConnectivityNeeded", True)

    layout = home.HomeLayout()

    self.localtime.return_value = datetime.date(2026, 9, 30).timetuple()
    layout.show_event()

    assert "Wednesday, September 30" not in self.text_positions(layout)

    self.localtime.return_value = datetime.date(2026, 5, 1).timetuple()
    layout.show_event()

    assert self.text_positions(layout)["Friday, May 1"] > layout.alert_notif_rect.x + layout.alert_notif_rect.width

  def test_unknown_day(self, mocker):
    self.system_time_valid.return_value = False

    assert frogpilot_home.get_date_text() == ""

    self.system_time_valid.return_value = True
    mocker.patch.object(frogpilot_home.time, "tzname", ("UTC", "UTC"))

    assert frogpilot_home.get_date_text() == ""
