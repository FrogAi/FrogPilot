import os

from openpilot.common.params import Params
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.widgets import DialogResult, Widget
from openpilot.system.ui.widgets.confirm_dialog import ConfirmDialog, alert_dialog
from openpilot.system.ui.widgets.list_view import ITEM_TEXT_VALUE_COLOR, TextAction, ToggleAction
from openpilot.system.ui.widgets.scroller_tici import Scroller

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_variables
from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_menu
from openpilot.frogpilot.selfdrive.ui.layouts.settings.frogpilot_number_control import FrogPilotNumberControl
from openpilot.frogpilot.selfdrive.ui.layouts.settings.frogpilot_picker_control import FrogPilotPickerControl
from openpilot.frogpilot.system.ui.widgets.frogpilot_list_view import (FrogPilotButtonAction, FrogPilotListHeading, FrogPilotListItem,
                                                                       FrogPilotMultipleAction, FrogPilotMultipleButtonAction,
                                                                       FrogPilotToggleButtonAction)

DESCRIPTIONS_NOTICE = tr_noop(
  "Each setting shows the start of its description the first time you see it. " +
  "Tap its name at any time to read the whole description, and tap again to close it."
)
DEVELOPER_LEVEL_WARNING = tr_noop(
  'Switch to "Developer"? ' +
  "It adds settings that can make openpilot drive unsafely if they're set wrong.<br><br>" +
  "If you've changed any of them before, your choices are used again. " +
  "Choosing a lower level hides them and stops using them."
)
STARTING_LEVEL_NOTICE = tr_noop(
  'FrogPilot set your "Settings Level" to "{}", based on the driving hours and settings saved on this device. ' +
  "Change it at any time at the top of FrogPilot's settings."
)
TUNING_LEVEL_DESCRIPTION = tr_noop(
  "<b>Choose how many of FrogPilot's settings you see, with FrogPilot's recommended values used for the hidden ones.</b> " +
  "Your choices stop being used while they're hidden, so switching levels can change how openpilot drives or turn something you turned off back on. " +
  "They come back when you choose a level that shows them.<br><br>" +
  "Minimal - Only the basic settings, for when you're new to openpilot<br>" +
  "Standard - Adds more settings, for when you've driven with openpilot for a while<br>" +
  "Advanced - Adds finer control of driving, sounds, and the screen, for when you know how openpilot drives your car<br>" +
  "Developer - Adds the rest, including gas, brake, and steering values that can make openpilot drive unsafely if they're set wrong<br><br>" +
  "Default: Minimal, Standard, or Advanced, based on the driving hours and settings saved on this device."
)

# The brackets keep a catalog from mixing these up with stock's same words, and never show on screen, since every catalog drops them
TUNING_LEVEL_LABELS = {
  "MINIMAL": tr_noop("Minimal (tuning level)"),
  "STANDARD": tr_noop("Standard (tuning level)"),
  "ADVANCED": tr_noop("Advanced (tuning level)"),
  "DEVELOPER": tr_noop("Developer (tuning level)"),
}


class FrogPilotLayout(Widget):
  def __init__(self):
    super().__init__()

    self._pages_below = []

    self._level_in_force = frogpilot_variables.TUNING_LEVELS["MINIMAL"]

    self._tuning_level_action = FrogPilotMultipleButtonAction([lambda name=name: tr(TUNING_LEVEL_LABELS[name]) for name in frogpilot_variables.TUNING_LEVELS],
                                                              callback=self._on_tuning_level_selected)

    self._params = Params()

  def _light_tuning_level_button(self):
    self._tuning_level_action.set_selected_button(self._level_in_force)

  def _new_action_button(self, button):
    action = FrogPilotButtonAction(tr(button["button"]))
    action.set_click_callback(lambda: self._on_action(button))
    action.set_enabled(ui_state.is_offroad)

    return action

  def _new_item(self, name, **kwargs):
    item = FrogPilotListItem(**kwargs)

    if item.description and name not in self._seen_descriptions:
      self._unseen_items[name] = item

    return item

  def _new_page_button(self, rows, text):
    button = FrogPilotButtonAction(text)
    button.set_click_callback(lambda: self._open_page(rows))
    button.set_visible(lambda: any(is_shown(row) for row in rows))

    return button

  def _new_row(self, row, stats):
    if "heading" in row:
      return FrogPilotListHeading(tr(row["heading"]))

    if callable(row["description"]):
      description = row["description"](stats)
    else:
      description = tr(row["description"])

    if "buttons" in row:
      buttons = []
      for button in row["buttons"]:
        if "rows" in button:
          buttons.append(self._new_page_button(button["rows"], tr(button["button"])))
        else:
          buttons.append(self._new_action_button(button))

      action_item = FrogPilotMultipleAction(buttons)
    elif "value" in row:
      action_item = TextAction(row["value"](ui_state.is_metric, stats), ITEM_TEXT_VALUE_COLOR)
    elif "key" not in row:
      action_item = self._new_page_button(row["rows"], tr("MANAGE"))
    elif row["kind"] == "number":
      action_item = FrogPilotNumberControl(self._params, row)
    else:
      if row["kind"] == "picker":
        action_item = FrogPilotPickerControl(self._params, row)
      else:
        action_item = ToggleAction(callback=lambda state: self._on_toggle(row, state), initial_state=self._params.get_bool(row["key"]))

      if needs_restart(row):
        action_item.set_enabled(lambda: not ui_state.engaged)
        description += " " + tr("Changing this setting will restart openpilot if the car is powered on.")

      if isinstance(action_item, ToggleAction) and "rows" in row:
        manage_button = self._new_page_button(row["rows"], tr("MANAGE"))
        manage_button.set_enabled(action_item.get_state)
        action_item = FrogPilotMultipleAction([manage_button, action_item])
      elif "toggles" in row:
        action_item = FrogPilotMultipleAction([*[self._new_toggle_button(toggle, action_item) for toggle in row["toggles"]], action_item])

    item = self._new_item(row.get("key", row["title"]), action_item=action_item, description=description, title=tr(row["title"]))
    item.set_visible(lambda: is_shown(row))

    if "icon" in row:
      item.set_icon(os.path.join(frogpilot_paths.FROGPILOT_ICONS_DIR, row["icon"]))

    return item

  def _new_section(self, section):
    action_item = FrogPilotMultipleAction([self._new_page_button(page["rows"], tr(page["button"])) for page in section["pages"]])

    item = self._new_item(section["title"], action_item=action_item, description=tr(section["description"]),
                          icon=os.path.join(frogpilot_paths.FROGPILOT_ICONS_DIR, section["icon"]), title=tr(section["title"]))
    item.set_visible(lambda: any(is_shown(page) for page in section["pages"]))

    return item

  def _new_toggle_button(self, toggle, switch):
    button = FrogPilotToggleButtonAction(tr(toggle["button"]), self._params.get_bool(toggle["key"]),
                                         lambda state: self._params.put_bool(toggle["key"], state, block=True))
    button.set_enabled(switch.get_state)

    return button

  def _on_action(self, button):
    def confirm_callback(result):
      if result == DialogResult.CONFIRM:
        button["callback"](self._params)

    gui_app.push_widget(ConfirmDialog(callback=confirm_callback, confirm_text=tr(button["confirm_text"]), text=tr(button["question"])))

  def _on_toggle(self, row, state):
    self._params.put_bool(row["key"], state, block=True)

    if needs_restart(row):
      self._params.put_bool("OnroadCycleRequested", True, block=True)

  def _on_tuning_level_selected(self, tuning_level):
    if tuning_level == frogpilot_variables.TUNING_LEVELS["DEVELOPER"] and tuning_level != self._level_in_force:
      def confirm_callback(result):
        if result == DialogResult.CONFIRM:
          self._save_tuning_level(tuning_level)
        else:
          self._light_tuning_level_button()

      gui_app.push_widget(ConfirmDialog(callback=confirm_callback, confirm_text=tr("Switch"), rich=True, text=tr(DEVELOPER_LEVEL_WARNING)))
    else:
      self._save_tuning_level(tuning_level)

  def _open_unseen_descriptions(self, rect):
    names = [name for name, item in self._unseen_items.items() if item.is_visible]

    for name in names:
      item = self._unseen_items.pop(name)
      item.set_parent_rect(rect)  # the description's height depends on the width, which the scroller only sets after using the height
      item.show_description_start()

    if names:
      self._seen_descriptions += names
      self._params.put("SeenDescriptions", self._seen_descriptions)

  def _open_page(self, rows):
    self._scroller.hide_event()

    self._pages_below.append((self._scroller, self._unseen_items))

    stats = self._params.get("FrogPilotStats", return_default=True)

    self._unseen_items = {}
    self._scroller = new_scroller([self._new_row(row, stats) for row in rows])

  def _render(self, rect):
    if self._unseen_items:
      self._open_unseen_descriptions(rect)

    self._scroller.render(rect)

  def _save_tuning_level(self, tuning_level):
    self._params.put("TuningLevel", tuning_level, block=True)
    self._params.put_bool("TuningLevelConfirmed", True, block=True)

    ui_state.request_toggles_update()

  def _show_first_page(self):
    self._unseen_items = {}

    tuning_level_item = self._new_item("TuningLevel", action_item=self._tuning_level_action, description=lambda: tr(TUNING_LEVEL_DESCRIPTION),
                                       icon=os.path.join(frogpilot_paths.FROGPILOT_ICONS_DIR, "icon_tuning.png"), title=lambda: tr("Settings Level"))

    self._scroller = new_scroller([tuning_level_item, *[self._new_section(section) for section in frogpilot_menu.SECTIONS]])

  def _update_state(self):
    super()._update_state()

    if ui_state.frogpilot_toggles is not None and ui_state.frogpilot_toggles.tuning_level != self._level_in_force:
      self._level_in_force = ui_state.frogpilot_toggles.tuning_level
      self._light_tuning_level_button()

  def go_back(self):
    if not self._pages_below:
      return False

    self._scroller.hide_event()

    self._scroller, self._unseen_items = self._pages_below.pop()

    return True

  def hide_event(self):
    super().hide_event()
    self._pages_below.clear()
    self._scroller.hide_event()

  def show_event(self):
    super().show_event()
    self._seen_descriptions = self._params.get("SeenDescriptions", return_default=True)

    self._light_tuning_level_button()
    self._show_first_page()

    if not set(self._seen_descriptions) - {frogpilot_variables.SHARE_DATA_NOTICE_NAME}:
      gui_app.push_widget(alert_dialog(tr(DESCRIPTIONS_NOTICE)))

    if not ui_state.ignition and not self._params.get_bool("TuningLevelConfirmed"):
      starting_level = frogpilot_variables.get_starting_level(self._params)

      gui_app.push_widget(ConfirmDialog(callback=lambda _: self._save_tuning_level(frogpilot_variables.TUNING_LEVELS[starting_level]), cancel_text="",
                                        confirm_text=tr("OK"), text=tr(STARTING_LEVEL_NOTICE).format(tr(TUNING_LEVEL_LABELS[starting_level]))))


def is_shown(entry):
  if "key" in entry:
    return ui_state.frogpilot_toggles is not None and ui_state.frogpilot_toggles.applies[entry["key"]]
  elif "rows" in entry:
    return any(is_shown(row) for row in entry["rows"])
  else:
    return True


def needs_restart(row):
  return row.get("needs_restart", False) or any(needs_restart(child) for child in row.get("rows", []))


def new_scroller(items):
  return Scroller(items, line_separator=True, spacing=0)
