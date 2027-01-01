import math
import raylib_nb as rl
import time

from openpilot.selfdrive.ui.layouts.settings.initial_cruise_speed import REPEAT_DELAY, VALUE_FONT_SIZE
from openpilot.system.ui.lib.application import FontWeight, TextAlignment, gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets.button import Button, ButtonStyle
from openpilot.system.ui.widgets.confirm_dialog import alert_dialog
from openpilot.system.ui.widgets.label import gui_label
from openpilot.system.ui.widgets.list_view import BUTTON_BORDER_RADIUS, BUTTON_HEIGHT, RIGHT_ITEM_PADDING, ItemAction

FAST_STEPS = 5          # steps, a held button moves this many at once from the first multiple of it past this many single steps
REPEAT_INTERVAL = 0.15  # s, between a held button's steps

STEP_BUTTON_WIDTH = 150

VALUE_COLOR = rl.Color(224, 232, 121, 255)


class FrogPilotNumberControl(ItemAction):
  def __init__(self, params, row):
    super().__init__()

    self._held_steps = 0

    self._decimals = len(str(row["step"]).partition(".")[2])

    self._maximum = row["maximum"]
    self._minimum = row["minimum"]
    self._step = row["step"]

    self._next_step_time = math.inf

    self._key = row["key"]
    self._unit = tr(row["unit"])
    self._warning = tr(row.get("warning", ""))
    self._zero_text = tr(row.get("zero_text", ""))

    self._decrease = self._new_button("-", -1)
    self._decrease.set_enabled(lambda: self._value > self._minimum and self.enabled)

    self._increase = self._new_button("+", 1)
    self._increase.set_enabled(lambda: self._value < self._maximum and self.enabled)

    self._params = params

    self._saved_value = self._params.get(self._key, return_default=True)
    self._value = self._saved_value
    self._move(0)

    text_width = max(measure_text_cached(gui_app.font(FontWeight.NORMAL), self._get_text(value), VALUE_FONT_SIZE).x
                     for value in (self._maximum, self._minimum))
    self.set_rect(rl.Rectangle(0, 0, text_width + 2 * (RIGHT_ITEM_PADDING + STEP_BUTTON_WIDTH), 0))

  def _get_text(self, value):
    if value == 0 and self._zero_text:
      return self._zero_text
    else:
      return f"{value:.{self._decimals}f}{self._unit}"

  def _handle_mouse_press(self, mouse_pos):
    self._held_steps = 0
    self._next_step_time = time.monotonic() + REPEAT_DELAY

  def _move(self, steps):
    self._value = max(self._minimum, min(self._maximum, round(self._value + steps * self._step, 10)))

  def _new_button(self, text, direction):
    button = self._child(Button(text, lambda: self._on_click(direction), VALUE_FONT_SIZE, button_style=ButtonStyle.PILL,
                                border_radius=BUTTON_BORDER_RADIUS, text_padding=0))
    button.set_touch_valid_callback(self._touch_valid)

    return button

  def _on_click(self, direction):
    if self._warning:
      gui_app.push_widget(alert_dialog(self._warning))

      self._warning = ""
    elif self._held_steps == 0:
      self._move(direction)

  def _process_mouse_events(self):
    super()._process_mouse_events()

    direction = self._increase.is_pressed - self._decrease.is_pressed

    # A button that a flick took off the screen never sees the finger lift, so it still counts as pressed
    if direction == 0 or self._warning or not gui_app.last_mouse_event.left_down:
      self._held_steps = 0
      self._next_step_time = math.inf

      self._save()
    elif time.monotonic() >= self._next_step_time:
      if self._held_steps > FAST_STEPS and round(self._value / self._step) % FAST_STEPS == 0:
        direction *= FAST_STEPS

      self._move(direction)

      self._held_steps += 1
      self._next_step_time += REPEAT_INTERVAL

  def _render(self, rect):
    increase_x = rect.x + rect.width - STEP_BUTTON_WIDTH
    decrease_x = increase_x - RIGHT_ITEM_PADDING - STEP_BUTTON_WIDTH

    y = rect.y + (rect.height - BUTTON_HEIGHT) / 2
    self._decrease.render(rl.Rectangle(decrease_x, y, STEP_BUTTON_WIDTH, BUTTON_HEIGHT))
    self._increase.render(rl.Rectangle(increase_x, y, STEP_BUTTON_WIDTH, BUTTON_HEIGHT))

    gui_label(rl.Rectangle(rect.x, y, decrease_x - RIGHT_ITEM_PADDING - rect.x, BUTTON_HEIGHT), self._get_text(self._value), VALUE_FONT_SIZE, VALUE_COLOR,
              alignment=TextAlignment.RIGHT, elide_right=False)

  def _save(self):
    if self._value != self._saved_value:
      self._saved_value = type(self._saved_value)(self._value)
      self._params.put(self._key, self._saved_value, block=True)

  def hide_event(self):
    super().hide_event()

    self._save()
