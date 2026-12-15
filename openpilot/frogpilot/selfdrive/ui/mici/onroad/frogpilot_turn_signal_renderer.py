from openpilot.system.ui.lib.application import gui_app

from openpilot.frogpilot.selfdrive.ui.onroad.frogpilot_turn_signal_renderer import FrogPilotTurnSignalRenderer as BaseFrogPilotTurnSignalRenderer


class FrogPilotTurnSignalRenderer(BaseFrogPilotTurnSignalRenderer):
  SMALL_ALERT_LIFT = 0

  def __init__(self):
    super().__init__()

    self._last_frame = 0

  def _fits_with(self, alert):
    return super()._fits_with(alert) or alert.alert_type.startswith("preLaneChange")

  def _update_state(self):
    # The small screen's road view gets no show_event when it's shown again
    if gui_app.frame != self._last_frame + 1:
      self._signal = None

    self._last_frame = gui_app.frame
