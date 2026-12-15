from openpilot.selfdrive.ui.onroad.alert_renderer import ALERT_HEIGHTS, ALERT_MARGIN, AlertSize, get_alert
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.widgets import Widget

LIFT_TIME = 0.25         # s, up over a small alert and back down
STILL_CROSSING_TIME = 2  # s, for a theme whose crossing is a still picture


class FrogPilotTurnSignalRenderer(Widget):
  SMALL_ALERT_LIFT = ALERT_HEIGHTS[AlertSize.small] - ALERT_MARGIN

  def __init__(self):
    super().__init__()

    self._start_frame = 0

    self._lift = 0.0

    self._signal = None

  def show_event(self):
    super().show_event()
    self._signal = None

  def _render(self, rect):
    CS = ui_state.sm["carState"]

    if ui_state.theme is None or CS.leftBlinker == CS.rightBlinker or not ui_state.received_since_started("carState"):
      self._signal = None

      return False

    alert = get_alert(ui_state.sm)

    fits = alert is None or self._fits_with(alert)

    self._update_lift(alert is not None and fits)

    if CS.rightBlinker:
      blindspot = CS.rightBlindspot
    else:
      blindspot = CS.leftBlindspot

    if self._signal != (blindspot, CS.rightBlinker):
      self._signal = (blindspot, CS.rightBlinker)
      self._start_frame = gui_app.frame

    if not fits:
      return False

    frame = gui_app.frame - self._start_frame

    if blindspot:
      animation = ui_state.theme.turn_signal_blindspot

      offsets = [animation.width]
    else:
      animation = ui_state.theme.turn_signal

      offsets = get_crossing_offsets(animation, frame, rect.width)

    y = rect.y + rect.height - animation.height - round(self._lift)

    for offset in offsets:
      if CS.rightBlinker:
        x = rect.x - animation.width + offset
      else:
        x = rect.x + rect.width - offset

      animation.draw(frame, x, y, CS.rightBlinker)

    return True

  def _fits_with(self, alert):
    return alert.size == AlertSize.small

  def _update_lift(self, lifted):
    if lifted:
      lift = self.SMALL_ALERT_LIFT
    else:
      lift = 0

    if self._signal is None:
      self._lift = lift

    step = self.SMALL_ALERT_LIFT / (LIFT_TIME * gui_app.target_fps)
    self._lift += min(max(lift - self._lift, -step), step)


def get_crossing_offsets(animation, frame, road_width):
  wide = animation.animated and animation.width >= road_width

  if animation.animated:
    crossing_frames = animation.play_frames
  else:
    crossing_frames = STILL_CROSSING_TIME * gui_app.target_fps

  if wide:
    distance = animation.width
  else:
    distance = animation.width + road_width

  crossings, elapsed = divmod(frame, crossing_frames)

  offset = round(distance * elapsed / crossing_frames)

  if crossings and wide:
    return [offset, offset + animation.width]
  else:
    return [offset]
