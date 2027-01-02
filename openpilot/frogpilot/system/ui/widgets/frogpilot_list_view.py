import raylib_nb as rl

from collections.abc import Callable

from openpilot.system.ui.lib.application import FontWeight, TextAlignment, gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets.label import Label
from openpilot.system.ui.widgets.list_view import (BUTTON_FONT_SIZE, BUTTON_FONT_WEIGHT, BUTTON_HEIGHT, BUTTON_WIDTH, ITEM_BASE_WIDTH,
                                                   ITEM_DESC_FONT_SIZE, ITEM_DESC_TEXT_COLOR, ITEM_PADDING, RIGHT_ITEM_PADDING, TEXT_PADDING,
                                                   ButtonAction, ItemAction, ListItem, MultipleButtonAction, _resolve_value)


class FrogPilotButtonAction(ButtonAction):
  def _render(self, rect: rl.Rectangle):
    self._button.set_enabled(self.enabled)
    self._button.render(rl.Rectangle(rect.x, rect.y + (rect.height - BUTTON_HEIGHT) / 2, rect.width, BUTTON_HEIGHT))

  def get_width_hint(self) -> float:
    text_width = measure_text_cached(gui_app.font(BUTTON_FONT_WEIGHT), self.text, BUTTON_FONT_SIZE).x

    return max(BUTTON_WIDTH, text_width + 2 * TEXT_PADDING)


class FrogPilotListHeading(Label):
  def __init__(self, text: str):
    super().__init__(text, ITEM_DESC_FONT_SIZE, FontWeight.BOLD, TextAlignment.LEFT, text_color=ITEM_DESC_TEXT_COLOR, text_padding=ITEM_PADDING)

    self.set_rect(rl.Rectangle(0, 0, ITEM_BASE_WIDTH, FrogPilotListItem._base_height))


class FrogPilotListItem(ListItem):
  _start_shown = False

  _base_height = 144

  def _parse_description(self, new_desc):
    # Waits until the description is opened, since parsing all of them is most of what opening a page takes
    if self.description_visible:
      super()._parse_description(new_desc)

  def _set_description_visible(self, visible: bool):
    # The first tap on a row that only shows the start opens the rest
    if self._start_shown:
      self._start_shown = False
      self.description_visible = False
      visible = True

    if visible:
      super()._parse_description(self.description)

    super()._set_description_visible(visible)

  def hide_event(self):
    super().hide_event()
    self.action_item.hide_event()

  def show_description_start(self):
    start, _, rest = self.description.partition("</b>")

    self._start_shown = bool(rest)

    self._html_renderer.parse_html_content(start)
    super()._set_description_visible(True)


class FrogPilotMultipleAction(ItemAction):
  def __init__(self, actions: list[ItemAction]):
    super().__init__()

    self._actions = actions

  def _render(self, rect: rl.Rectangle):
    x = rect.x

    for action in self._actions:
      if action.is_visible:
        width = action.get_width_hint()
        action.render(rl.Rectangle(x, rect.y, width, rect.height))

        x += width + RIGHT_ITEM_PADDING

  def get_width_hint(self) -> float:
    widths = [action.get_width_hint() for action in self._actions if action.is_visible]

    return sum(widths) + (len(widths) - 1) * RIGHT_ITEM_PADDING

  def set_touch_valid_callback(self, touch_callback: Callable[[], bool]) -> None:
    super().set_touch_valid_callback(touch_callback)

    for action in self._actions:
      action.set_touch_valid_callback(touch_callback)


class FrogPilotMultipleButtonAction(MultipleButtonAction):
  def __init__(self, buttons: list[str | Callable[[], str]], callback: Callable):
    super().__init__(buttons, BUTTON_WIDTH, callback=callback)

  def get_width_hint(self) -> float:
    text_width = max(measure_text_cached(self._font, _resolve_value(text), 40).x for text in self.buttons)
    self.button_width = max(BUTTON_WIDTH, text_width + 2 * TEXT_PADDING)

    return len(self.buttons) * self.button_width + (len(self.buttons) - 1) * RIGHT_ITEM_PADDING


class FrogPilotToggleButtonAction(FrogPilotMultipleButtonAction):
  def __init__(self, text: str | Callable[[], str], initial_state: bool, callback: Callable[[bool], None]):
    super().__init__([text], self._on_tap)

    self._state = initial_state

    self._toggle_callback = callback

    self._light_button()

  def _light_button(self):
    if self._state:
      self.selected_button = 0
    else:
      self.selected_button = -1

  def _on_tap(self, _):
    self._state = not self._state
    self._light_button()

    self._toggle_callback(self._state)
