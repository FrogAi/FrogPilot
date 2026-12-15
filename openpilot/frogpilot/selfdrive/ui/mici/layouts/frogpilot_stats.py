import raylib_nb as rl

from openpilot.system.ui.lib.application import FontWeight, TextAlignment
from openpilot.system.ui.widgets import Widget
from openpilot.system.ui.widgets.label import gui_label

from openpilot.frogpilot.common import frogpilot_colors
from openpilot.frogpilot.selfdrive.ui.lib.frogpilot_drive_stats import FrogPilotDriveStats

COLUMNS = [(158, 115), (273, 138), (411, 111)]  # px, x and width

LABEL_COLOR = rl.Color(*frogpilot_colors.LABEL_GRAY)

ROW_HEIGHT = 60  # px


class FrogPilotStatsLayout(Widget):
  def __init__(self):
    super().__init__()

    self._in_view = False

    self._drive_stats = FrogPilotDriveStats()

  def _render(self, rect: rl.Rectangle):
    groups = self._drive_stats.get_groups()

    _, _, label_columns = groups[0]

    for (x, width), (_, label) in zip(COLUMNS, label_columns, strict=True):
      gui_label(rl.Rectangle(rect.x + x, rect.y + 10, width, 42), label, 26, LABEL_COLOR, FontWeight.ROMAN, TextAlignment.RIGHT)

    y = rect.y + 52

    for title, color, columns in groups:
      gui_label(rl.Rectangle(rect.x + 14, y, 160, ROW_HEIGHT), title, 26, color, FontWeight.MEDIUM)

      for (x, width), (number, _) in zip(COLUMNS, columns, strict=True):
        gui_label(rl.Rectangle(rect.x + x, y, width, ROW_HEIGHT), number, 32, rl.WHITE, FontWeight.MEDIUM, TextAlignment.RIGHT)

      y += ROW_HEIGHT

  def _update_state(self):
    in_view = self.rect.x > -self.rect.width / 2

    # The page gets no show_event when it comes into view, and a swipe to home can go too far and show some of it
    if in_view and not self._in_view:
      self._drive_stats.outdated = True
      self._drive_stats.refresh()

    self._in_view = in_view
