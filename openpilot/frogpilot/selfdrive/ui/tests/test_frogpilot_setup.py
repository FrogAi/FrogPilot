import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.common.test import Mocker
from openpilot.selfdrive.ui.layouts.home import HomeLayout
from openpilot.selfdrive.ui.lib.prime_state import PrimeType
from openpilot.selfdrive.ui.ui_state import ui_state

from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase


class TestFrogPilotSetup(WindowTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)

    self.draw_text = mocker.patch.object(rl, "draw_text_ex")

    mocker.patch.object(ui_state.prime_state, "prime_type", PrimeType.NONE)

  def cards(self, layout):
    self.draw_text.reset_mock()
    layout.render(rl.Rectangle(300, 0, 1860, 1080))

    return {call.args[1] for call in self.draw_text.call_args_list} & {"Finish Setup", "Firehose Mode", "Uploads Paused"}

  def test_changed_setting(self):
    params = Params()

    layout = HomeLayout()

    for no_uploads, only_while_driving, prime_type, card in (
      (False, False, PrimeType.NONE, "Firehose Mode"),
      (True, False, PrimeType.NONE, "Uploads Paused"),
      (True, True, PrimeType.NONE, "Firehose Mode"),
      (True, False, PrimeType.UNPAIRED, "Finish Setup"),
    ):
      params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)
      ui_state.prime_state.prime_type = prime_type

      layout.show_event()

      assert self.cards(layout) == {card}, (no_uploads, only_while_driving, prime_type)

  def test_startup(self):
    Params().put_bool("NoUploads", True, block=True)

    assert self.cards(HomeLayout()) == {"Uploads Paused"}
