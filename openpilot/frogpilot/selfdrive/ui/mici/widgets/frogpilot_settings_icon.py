import raylib_nb as rl

from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.widgets.icon_widget import IconWidget


class FrogPilotSettingsIcon(IconWidget):
  def _render(self, _) -> None:
    color = ui_state.theme_color("Sidebar1", rl.Color(255, 255, 255, int(self._opacity * 255)))
    rl.draw_texture_ex(self._texture, rl.Vector2(self._rect.x, self._rect.y), 0.0, 1.0, color)
