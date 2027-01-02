import os

from types import SimpleNamespace

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib import wrap_text as module
from openpilot.system.ui.lib.wrap_text import NO_LINE_END, NO_LINE_START, wrap_text

CHINESE = "openpilot 会持续监控驾驶员（使用 comma 3X 时也一样）。请访问 https://docs.comma.ai，了解“如何开始”……谢谢！"
JAPANESE = "openpilotは、運転者が常に前方を見ていることを確認します。「注意」が表示されたら、ハンドルを握ってください。"
OTHERS = {
  "en": "Press the button (or hold it) to set the speed. Read https://docs.comma.ai/how-to-use-it for more!",
  "ko": "버튼을 눌러 속도를 설정하세요. 자세한 내용은 https://docs.comma.ai 를 참조하세요.",
}


class TestWrapText(OpenpilotTestCase):
  def wrap(self, mocker, text, width):
    # every character is as wide as it is on screen, 1 for a Latin letter and 2 for the rest
    mocker.patch.object(module, "font_fallback", lambda font: font)
    mocker.patch.object(module, "measure_text_cached", lambda font, text, *_: SimpleNamespace(x=sum(1 + (ord(c) > 0x2e80) for c in text)))
    module._cache.clear()
    return wrap_text(rl.Font(), text, 40, width)

  def test_chinese_and_japanese(self, mocker):
    for text in (CHINESE, JAPANESE):
      for width in range(24, 100):
        lines = self.wrap(mocker, text, width)
        assert "".join(lines).replace(" ", "") == text.replace(" ", "")
        assert not any(line[0] in NO_LINE_START or line[-1] in NO_LINE_END for line in lines), (width, lines)
        assert any("openpilot" in line for line in lines), (width, lines)

  def test_lines_are_filled(self, mocker):
    lines = self.wrap(mocker, JAPANESE.replace("openpilot", ""), 40)
    assert all(sum(1 + (ord(c) > 0x2e80) for c in line) > 30 for line in lines[:-1]), lines

  def test_other_languages_break_at_spaces(self, mocker):
    for text in OTHERS.values():
      for width in range(48, 100):
        assert " ".join(self.wrap(mocker, text, width)) == text
