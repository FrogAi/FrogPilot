import raylib_nb as rl

from openpilot.selfdrive.ui.widgets.offroad_alerts import ActionButton, AlertConstants, ButtonStyle, OffroadAlert
from openpilot.system.ui.lib.multilang import tr

from openpilot.frogpilot.common import frogpilot_utilities


class FrogPilotOffroadAlert(OffroadAlert):
  def __init__(self):
    super().__init__()

    self._pedal_missing_btn = ActionButton(lambda: tr("Use openpilot Without Pedal"), style=ButtonStyle.DARK)
    self._pedal_missing_btn.set_click_callback(self._forget_pedal)

  def _forget_pedal(self):
    frogpilot_utilities.forget_pedal(self.params)

    if self.dismiss_callback:
      self.dismiss_callback()

  def _render_footer(self, rect: rl.Rectangle):
    super()._render_footer(rect)

    pedal_missing_x = rect.x + rect.width - AlertConstants.MARGIN - self._pedal_missing_btn.rect.width
    self._pedal_missing_btn.set_position(pedal_missing_x, self.dismiss_btn.rect.y)
    self._pedal_missing_btn.render()

  def refresh(self):
    active_count = super().refresh()

    # comma's button takes the same place
    pedal_missing = any(alert.key == "Offroad_PedalMissing" and alert.visible for alert in self.sorted_alerts)
    self._pedal_missing_btn.set_visible(pedal_missing and not self.excessive_actuation_btn.is_visible)

    return active_count
