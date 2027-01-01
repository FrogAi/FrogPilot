import raylib_nb as rl

from openpilot.selfdrive.ui.ui_state import device
from openpilot.selfdrive.ui.widgets.prime import PrimeWidget
from openpilot.system.ui.lib.application import FontWeight
from openpilot.system.ui.widgets.label import gui_label

from openpilot.frogpilot.common import frogpilot_colors
from openpilot.frogpilot.selfdrive.ui.lib.frogpilot_drive_stats import FrogPilotDriveStats

LABEL_COLOR = rl.Color(*frogpilot_colors.LABEL_GRAY)


class FrogPilotStatsWidget(PrimeWidget):
  def __init__(self):
    super().__init__()

    self._drive_stats = FrogPilotDriveStats()

    # The screen turns off on this, so the stats are next drawn when it turns back on
    device.add_interactive_timeout_callback(self.show_event)

  def _render_drive_stats(self, rect: rl.Rectangle):
    rl.draw_rectangle_rounded(rect, 0.025, 10, self.PRIME_BG_COLOR)

    group_height = (rect.height - 45) / 3
    x = rect.x + 50
    y = rect.y + 25

    for title, color, columns in self._drive_stats.get_groups():
      self._render_group(rl.Rectangle(x, y, rect.width - 100, group_height), title, color, columns)

      y += group_height

  def _render_for_non_prime_users(self, rect: rl.Rectangle):
    self._render_drive_stats(rect)

  def _render_for_prime_user(self, rect: rl.Rectangle):
    super()._render_for_prime_user(rect)
    self._render_drive_stats(rl.Rectangle(rect.x, rect.y + 255, rect.width, rect.height - 255))

  def _render_group(self, rect: rl.Rectangle, title: str, color: rl.Color, columns: list[tuple[str, str]]):
    column_width = rect.width / 3
    row_height = 0.3 * rect.height
    x = rect.x

    gui_label(rl.Rectangle(x, rect.y, rect.width, row_height), title, 50, color, FontWeight.MEDIUM)

    for number, label in columns:
      gui_label(rl.Rectangle(x, rect.y + row_height, column_width, row_height), number, 65)
      gui_label(rl.Rectangle(x, rect.y + 2 * row_height, column_width, row_height), label, 50, LABEL_COLOR)

      x += column_width

  def refresh(self):
    self._drive_stats.refresh()

  def show_event(self):
    super().show_event()

    self._drive_stats.outdated = True
