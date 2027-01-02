import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib.application import FontWeight, font_fallback, gui_app
from openpilot.system.ui.lib.multilang import multilang
from openpilot.system.ui.lib.text_measure import measure_text_cached


def draw(text):
  """Draws text and returns its top row and right column"""
  rl.begin_drawing()
  rl.clear_background(rl.BLACK)
  rl.draw_text_ex(gui_app.font(), text, rl.Vector2(0, 100), 40, 0, rl.WHITE)
  rows, columns = rl.cpu.screen()[::-1, :, 0].nonzero()
  rl.end_drawing()
  return int(rows.min()), int(columns.max())


class TestFontFallback(OpenpilotTestCase):
  def test_unifont_is_kept(self, mocker):
    mocker.patch.object(multilang, "_language", "th")
    mocker.patch.object(gui_app, "_fonts", {weight: mocker.MagicMock() for weight in FontWeight})
    fallback = mocker.patch.object(gui_app, "fallback_font").return_value

    unifont = gui_app.font(FontWeight.UNIFONT)
    assert font_fallback(unifont) is unifont
    assert font_fallback(gui_app.font(FontWeight.NORMAL)) is fallback


class TestThaiText(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    gui_app.init_window("test")
    self.addCleanup(gui_app.close)

  def test_mark_gaps(self, mocker):
    mocker.patch.object(multilang, "_language", "th")

    letters = "ระดบอลฟา ซงยงไมพรอม"
    text = "ระดับอัลฟา ซึ่งยังไม่พร้อม"
    width = measure_text_cached(gui_app.font(), text, 40).x

    assert abs(draw(text)[1] - width) < 5
    assert width - measure_text_cached(gui_app.font(), letters, 40).x < 10

  def test_stacked_marks(self, mocker):
    mocker.patch.object(multilang, "_language", "th")

    for single, stacked in (("ก่า", "ก่ำ"), ("ก่", "กั่"), ("ก้", "กิ้"), ("ก๊", "กี๊"), ("ก์", "กึ์"), ("ก่", "กื่")):
      assert draw(single)[0] - draw(stacked)[0] > 3, stacked

    assert draw("กู้")[0] == draw("ก้")[0]
