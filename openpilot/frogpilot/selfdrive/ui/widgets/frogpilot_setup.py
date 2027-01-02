import os

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.selfdrive.ui.widgets.setup import SetupWidget
from openpilot.system.ui.lib.application import FONT_SCALE, FontWeight, gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.wrap_text import wrap_text

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_utilities


class FrogPilotSetupWidget(SetupWidget):
  def __init__(self):
    super().__init__()

    self._params = Params()

    self._uploads_paused = frogpilot_utilities.are_uploads_paused(self._params)

    self._uploads_paused_icon = gui_app.texture(os.path.join(frogpilot_paths.FROGPILOT_ICONS_DIR, "icon_wifi_uploading_disabled.png"), 64, 64)

  def _render_firehose_prompt(self, rect: rl.Rectangle):
    if self._uploads_paused:
      self._render_uploads_paused(rect)
    else:
      super()._render_firehose_prompt(rect)

  def _render_uploads_paused(self, rect: rl.Rectangle):
    spacing = 34

    w = rect.width - 112
    x = rect.x + 56
    y = rect.y + 32

    desc_font = gui_app.font(FontWeight.NORMAL)
    title_font = gui_app.font(FontWeight.MEDIUM)

    desc_text = tr('Your drives are not being sent automatically. To send them, turn off "Pause Uploads" in settings.')
    wrapped_desc = wrap_text(desc_font, desc_text, 40, int(w))
    wrapped_title = wrap_text(title_font, tr("Uploads Paused"), 64, int(w - 64 - spacing))

    height = 32 + len(wrapped_title) * 64 * FONT_SCALE + spacing + len(wrapped_desc) * 40 * FONT_SCALE + 40
    rl.draw_rectangle_rounded(rl.Rectangle(rect.x, rect.y, rect.width, height), 0.07, 20, rl.Color(51, 51, 51, 255))

    rl.draw_texture_ex(self._uploads_paused_icon, rl.Vector2(x, y + 8), 0.0, 1.0, rl.WHITE)

    for line in wrapped_title:
      rl.draw_text_ex(title_font, line, rl.Vector2(x + 64 + spacing, y), 64, 0, rl.WHITE)
      y += 64 * FONT_SCALE

    y += spacing

    for line in wrapped_desc:
      rl.draw_text_ex(desc_font, line, rl.Vector2(x, y), 40, 0, rl.WHITE)
      y += 40 * FONT_SCALE

  def show_event(self):
    super().show_event()

    self._uploads_paused = frogpilot_utilities.are_uploads_paused(self._params)
