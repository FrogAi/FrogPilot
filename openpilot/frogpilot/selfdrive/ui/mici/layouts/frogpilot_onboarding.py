import raylib_nb as rl

from openpilot.selfdrive.ui.mici.widgets.button import BigParamControl, BigPillButton
from openpilot.selfdrive.ui.mici.widgets.dialog import BigConfirmationCircleButton
from openpilot.selfdrive.ui.ui_state import device, ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.widgets.html_render import ElementType, HtmlRenderer
from openpilot.system.ui.widgets.layouts import HBoxLayout
from openpilot.system.ui.widgets.scroller import ITEM_SPACING, NavScroller, Scroller

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.selfdrive.ui.layouts import frogpilot_onboarding
from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_menu


class FrogPilotShareDataDescription(NavScroller):
  def __init__(self):
    super().__init__(horizontal=False)

    self._scroller.add_widget(new_text(frogpilot_menu.SHARE_DATA_TITLE, *frogpilot_menu.get_share_data_texts(ui_state.params)))


class FrogPilotShareDataPage(Scroller):
  def __init__(self, completed_callback):
    super().__init__(horizontal=False)

    self._completed_callback = completed_callback

    self._scroller.add_widget(new_text(*frogpilot_onboarding.get_share_data_page_texts(), frogpilot_onboarding.SHARE_DATA_DETAILS))

    if frogpilot_variables.is_sharing_always_on(ui_state.params):
      close_button = BigPillButton(tr(frogpilot_onboarding.SHARE_DATA_CLOSE))
      close_button.set_click_callback(self._on_close)

      self._scroller.add_widget(close_button)
    else:
      accept_button = BigConfirmationCircleButton(tr(frogpilot_onboarding.SHARE_DATA_ACCEPT),
                                                  gui_app.texture("icons_mici/setup/driver_monitoring/dm_check.png", 64, 64),
                                                  lambda: self._answer(True), exit_on_confirm=False)
      decline_button = BigConfirmationCircleButton(tr(frogpilot_onboarding.SHARE_DATA_DECLINE), gui_app.texture("icons_mici/setup/cancel.png", 64, 64),
                                                   lambda: self._answer(False), exit_on_confirm=False)

      self._scroller.add_widget(new_button_row(accept_button, decline_button, self._scroller))

  def _answer(self, share):
    frogpilot_onboarding.save_share_data_answer(share)

    self._completed_callback()

  def _on_close(self):
    frogpilot_onboarding.save_share_data_notice()

    self._completed_callback()

  @property
  def covers_screen(self) -> bool:
    return True

  def hide_event(self):
    super().hide_event()
    device.set_override_interactive_timeout(None)

  def show_event(self):
    super().show_event()
    device.set_override_interactive_timeout(5 * 60)


class FrogPilotShareDataToggle(BigParamControl):
  def __init__(self):
    super().__init__(tr(frogpilot_menu.SHARE_DATA_TITLE), "ShareFrogPilotData")

    self.set_long_press_callback(self._show_description)

  def _handle_mouse_release(self, mouse_pos):
    if frogpilot_variables.is_sharing_always_on(self.params):
      self._show_description()
    else:
      super()._handle_mouse_release(mouse_pos)

  def _show_description(self):
    gui_app.push_widget(FrogPilotShareDataDescription())


def new_button_row(accept_button, decline_button, scroller):
  for button in (accept_button, decline_button):
    button.set_touch_valid_callback(lambda: scroller.enabled and scroller.scroll_panel.is_touch_valid())

  buttons = HBoxLayout([decline_button, accept_button], ITEM_SPACING)
  buttons.set_rect(rl.Rectangle(0, 0, decline_button.rect.width + ITEM_SPACING + accept_button.rect.width, accept_button.rect.height))

  return buttons


def new_text(title, *parts):
  text = HtmlRenderer(text=f"<h3>{tr(title)}</h3>{'<br><br>'.join(tr(part) for part in parts)}", text_size={ElementType.P: 36})
  text.set_rect(rl.Rectangle(0, 0, gui_app.width, text.get_total_height(gui_app.width)))

  return text
