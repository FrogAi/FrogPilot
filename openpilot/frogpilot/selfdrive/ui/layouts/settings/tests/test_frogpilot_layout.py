import os

os.environ["RAYLIB_BACKEND"] = "headless"

import raylib_nb as rl

from functools import partialmethod

from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.test import Mocker
from openpilot.selfdrive.selfdrived.alertmanager import set_offroad_alert
from openpilot.selfdrive.ui import ui_state
from openpilot.selfdrive.ui.layouts.settings import developer, settings, software
from openpilot.system.ui.lib.application import MouseEvent, MousePos, gui_app
from openpilot.system.ui.lib.multilang import TRANSLATIONS_DIR, load_translations, multilang

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_layout, frogpilot_menu, frogpilot_number_control
from openpilot.frogpilot.selfdrive.ui.layouts.settings.frogpilot_number_control import FrogPilotNumberControl
from openpilot.frogpilot.system.frogpilotd import FrogPilotD
from openpilot.frogpilot.system.ui.widgets.frogpilot_list_view import FrogPilotListItem
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase, new_ui_state

GROUPED_KEY = "IsLdwEnabled"
NUMBER_KEY = "UptimeOnroad"
RESTART_KEY = "OpenpilotEnabledToggle"
SCREEN_KEY = "AlwaysOnDM"
SWITCH_KEY = "DisengageOnAccelerator"

CAR_PICKS = frogpilot_menu.get_car_picks()

PICK_MAKE = next(iter(CAR_PICKS))
PICK_NAME = next(iter(CAR_PICKS[PICK_MAKE]))

ALL_STATS_HEIGHT = len(frogpilot_menu.STATS_ROWS) * FrogPilotListItem._base_height

MENU_SECTIONS = frogpilot_menu.SECTIONS
SECTIONS = [
  {
    "description": "<b>About the section</b> The rest",
    "icon": "icon_tuning.png",
    "pages": [
      {
        "button": "DRIVING",
        "rows": [
          {
            "description": "<b>About the switch</b>",
            "key": SWITCH_KEY,
            "kind": "toggle",
            "rows": [
              {
                "description": "About the number",
                "key": NUMBER_KEY,
                "kind": "number",
                "maximum": 1.5,
                "minimum": 0.0,
                "step": 0.05,
                "title": "Number",
                "unit": " s",
              },
              {
                "description": "About the restart",
                "key": RESTART_KEY,
                "kind": "toggle",
                "needs_restart": True,
                "title": "Restart",
              },
            ],
            "title": "Switched",
          },
          {
            "description": "About the group",
            "rows": [
              {
                "description": "About the grouped setting",
                "key": GROUPED_KEY,
                "kind": "toggle",
                "title": "Grouped",
              },
            ],
            "title": "Group",
          },
        ],
      },
      {
        "button": "SCREEN",
        "rows": [
          {
            "description": "About the screen setting",
            "key": SCREEN_KEY,
            "kind": "toggle",
            "title": "Screen",
          },
        ],
      },
    ],
    "title": "Section",
  },
]


def new_number_control(maximum=10, step=5):
  return FrogPilotNumberControl(Params(), {"key": NUMBER_KEY, "maximum": maximum, "minimum": 0, "step": step, "unit": "%"})


def new_setting(tuning_level, parent=None):
  return {
    "cars": None,
    "parent": parent,
    "stock_value": False,
    "tuning_level": frogpilot_variables.TUNING_LEVELS[tuning_level],
  }


def row_names(rows):
  names = []
  for row in rows:
    if "title" in row:
      names.append(row.get("key", row["title"]))

    for children in ("buttons", "pages", "rows"):
      names += row_names(row.get(children, []))

  return names


def saved_tuning_level():
  return Params().get("TuningLevel"), Params().get_bool("TuningLevelConfirmed")


def space_above(text, texts):
  text_y = texts[text][1]

  return text_y - max(y for _, y in texts.values() if y < text_y)


class TestFrogPilotLayout(WindowTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(gui_app, "_height", 1080)
    mocker.patch.object(gui_app, "_last_mouse_event", None)
    mocker.patch.object(gui_app, "_mouse_events", [])
    mocker.patch.object(gui_app, "_nav_stack", [])
    mocker.patch.object(gui_app, "_width", 2160)

    self.process = FrogPilotD()

    self.ui_state = new_ui_state(mocker)
    self.ui_state._params_thread = mocker.Mock()
    self.ui_state.notifications = mocker.Mock()
    self.ui_state.prime_state = mocker.Mock()
    mocker.patch.object(frogpilot_layout, "ui_state", self.ui_state)
    mocker.patch.object(frogpilot_menu, "SECTIONS", [])
    mocker.patch.object(ui_state, "device")

    Params().put("SeenDescriptions", ["TuningLevel", *row_names(MENU_SECTIONS + SECTIONS)], block=True)

    self.layout = frogpilot_layout.FrogPilotLayout()
    self.set_level("ADVANCED")
    gui_app.push_widget(self.layout)

    self.draw_text = mocker.patch.object(rl, "draw_text_ex")

  def choose(self, *texts):
    for text in texts:
      self.tap_text(text)

  def fill_menu(self, mocker):
    mocker.patch.object(frogpilot_menu, "SECTIONS", SECTIONS)
    mocker.patch.object(frogpilot_variables, "SETTINGS", {
      **frogpilot_variables.SETTINGS,
      GROUPED_KEY: new_setting("DEVELOPER"),
      NUMBER_KEY: new_setting("ADVANCED", parent=SWITCH_KEY),
      RESTART_KEY: new_setting("ADVANCED", parent=SWITCH_KEY),
      SCREEN_KEY: new_setting("DEVELOPER"),
      SWITCH_KEY: new_setting("STANDARD"),
    })

    self.set_level("ADVANCED")
    self.layout.show_event()

  def lit(self):
    return list(frogpilot_variables.TUNING_LEVELS)[self.layout._tuning_level_action.selected_button]

  def open_car_page(self, mocker, brand="mock"):
    Params().put("CarParams", car.CarParams.new_message(brand=brand).to_bytes(), block=True)
    mocker.patch.object(frogpilot_menu, "SECTIONS", MENU_SECTIONS)

    self.ui_state.request_toggles_update()
    self.update_toggles()

    self.layout.show_event()
    self.tap_text("VEHICLE SETTINGS")

  def open_new_tab(self, mocker):
    mocker.patch.object(Params, "put", partialmethod(Params.put, block=True))

    self.layout = frogpilot_layout.FrogPilotLayout()
    gui_app.push_widget(self.layout)

  def open_settings(self, mocker):
    mocker.patch.object(developer, "ui_state", self.ui_state)
    mocker.patch.object(settings, "ui_state", self.ui_state)
    mocker.patch.object(software, "ui_state", self.ui_state)
    mocker.patch.object(settings, "WifiManager").return_value.ipv4_address = ""

    layout = settings.SettingsLayout()
    gui_app.push_widget(layout)

    return layout

  def render(self):
    gui_app.get_active_widget().render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))

  def set_level(self, name):
    self.layout._save_tuning_level(frogpilot_variables.TUNING_LEVELS[name])
    self.update_toggles()

  def tap(self, x, y):
    for pressed in (True, False):
      self.touch(x, y, pressed)

  def tap_switch(self, title):
    self.tap(gui_app.width - 100, self.texts()[title][1])

  def tap_text(self, text):
    self.tap(*self.texts()[text])

  def texts(self):
    self.draw_text.reset_mock()
    self.render()

    return {call.args[1]: (call.args[2].x, call.args[2].y) for call in self.draw_text.call_args_list}

  def touch(self, x, y, *presses):
    gui_app._mouse_events = [MouseEvent(left_down=pressed, left_pressed=pressed, left_released=not pressed, pos=MousePos(x, y), slot=0, t=0.0)
                             for pressed in presses]
    gui_app._last_mouse_event = gui_app._mouse_events[-1]
    self.render()

  def update_toggles(self):
    self.process.step()
    self.ui_state.update()

  def test_automatic_updates_switch(self, mocker):
    params = Params()
    params.put("GitBranch", "FrogPilot", block=True)
    params.put_bool("AutomaticUpdates", True, block=True)

    self.open_settings(mocker)
    self.tap_text("Software")
    self.tap_switch("Automatically Update FrogPilot")

    assert not params.get_bool("AutomaticUpdates")

    params.put("GitBranch", "FrogPilot-Testing", block=True)

    self.open_settings(mocker)
    self.tap_text("Software")

    assert "Automatically Update FrogPilot" not in self.texts()

  def test_car_pick(self, mocker):
    params = Params()
    set_offroad_alert("Offroad_PickCar", True)

    self.open_car_page(mocker)
    self.choose("SELECT", PICK_MAKE, "Select", PICK_NAME, "Select")

    assert params.get("PickedCar") == CAR_PICKS[PICK_MAKE][PICK_NAME]
    assert params.get("Offroad_PickCar") is None
    assert params.get_bool("OnroadCycleRequested")
    assert PICK_NAME in self.texts()

    self.choose("SELECT", PICK_MAKE, "Select")

    assert gui_app.get_active_widget().selection == PICK_NAME

    params.remove("OnroadCycleRequested")

    self.choose("Cancel", "SELECT", "Detect automatically", "Select")

    assert params.get("PickedCar") is None
    assert params.get_bool("OnroadCycleRequested")
    assert "Detect automatically" in self.texts()

  def test_car_pick_engaged(self, mocker):
    self.open_car_page(mocker)
    self.choose("SELECT", PICK_MAKE, "Select", PICK_NAME)

    mocker.patch.object(ui_state.UIState, "engaged", True)
    self.tap_text("Select")

    assert Params().get("PickedCar") is None

    self.tap_text("SELECT")

    assert gui_app.get_active_widget() == self.layout

  def test_car_pick_off_screen(self, mocker):
    self.open_car_page(mocker)
    self.choose("SELECT")

    last_make = list(CAR_PICKS)[-1]
    assert last_make not in self.texts()

    dialog = gui_app.get_active_widget()
    dialog.scroller.scroll_panel.set_offset(dialog.scroller.rect.y - dialog.option_buttons[-3].rect.y)
    self.choose(last_make, "Select")

    assert next(iter(CAR_PICKS[last_make])) in self.texts()

  def test_car_pick_renamed(self, mocker):
    Params().put("PickedCar", {"name": PICK_NAME, "platform": "OLD_PLATFORM"}, block=True)

    self.open_car_page(mocker)
    self.choose("SELECT", PICK_MAKE, "Select", PICK_NAME, "Select")

    assert Params().get("PickedCar") == CAR_PICKS[PICK_MAKE][PICK_NAME]

  def test_car_pick_unchanged(self, mocker):
    self.open_car_page(mocker)

    for texts in ((PICK_MAKE, "Cancel"), (PICK_MAKE, "Select", PICK_NAME, "Cancel"), ("Detect automatically", "Select")):
      self.choose("SELECT", *texts)

      assert gui_app.get_active_widget() == self.layout, texts
      assert Params().get("PickedCar") is None, texts
      assert not Params().get_bool("OnroadCycleRequested"), texts

  def test_custom_themes(self, mocker):
    Params().put_bool("CustomThemes", True, block=True)

    mocker.patch.object(frogpilot_menu, "SECTIONS", MENU_SECTIONS)

    layout = self.open_settings(mocker)
    self.tap_text("FrogPilot")
    self.tap_text("THEME")

    for themed in (False, True):
      self.tap_switch("Custom Themes")
      layout.hide_event()
      self.update_toggles()

      assert (self.ui_state.theme is not None) == themed

  def test_descriptions_first_visit(self, mocker):
    self.fill_menu(mocker)
    Params().remove("SeenDescriptions")

    self.open_new_tab(mocker)

    gui_app.pop_widget()
    self.layout.show_event()
    self.tap_text("OK")
    self.tap_text("DRIVING")

    assert "About the switch" in self.texts()

    self.layout.go_back()

    for shown in ({"About the section"}, {"About the section", "The rest"}, set()):
      assert self.texts().keys() & {"About the section", "The rest"} == shown, shown

      self.tap_text("Section")

    self.open_new_tab(mocker)

    assert gui_app.get_active_widget() == self.layout
    assert "About the section" not in self.texts()

    self.tap_text("DRIVING")

    assert "About the switch" not in self.texts()

  def test_descriptions_late_row(self, mocker):
    self.fill_menu(mocker)
    Params().put("SeenDescriptions", ["Section", SWITCH_KEY], block=True)
    Params().put_bool(SWITCH_KEY, True, block=True)

    self.open_new_tab(mocker)
    self.choose("DRIVING", "Switched", "MANAGE")
    self.layout.go_back()
    self.set_level("DEVELOPER")

    assert {"About the group", "About the switch"} <= self.texts().keys()

    self.tap_text("Group")

    assert "About the group" not in self.texts()

  def test_descriptions_row_height(self, mocker):
    self.fill_menu(mocker)
    Params().put("SeenDescriptions", ["Section"], block=True)

    self.open_new_tab(mocker)

    start = self.texts()

    self.tap_text("Settings Level")

    whole = self.texts()
    assert "Default: Minimal, Standard, or Advanced, based on the driving hours and settings saved on this device." in whole
    self.assertAlmostEqual(space_above("Section", start), space_above("Section", whole), delta=1)

  def test_descriptions_share_data_notice(self, mocker):
    params = Params()

    self.fill_menu(mocker)
    params.remove("SeenDescriptions")

    mocker.patch.object(Params, "put", partialmethod(Params.put, block=True))

    self.layout = frogpilot_layout.FrogPilotLayout()
    params.put("SeenDescriptions", [frogpilot_variables.SHARE_DATA_NOTICE_NAME])
    gui_app.push_widget(self.layout)
    self.tap_text("OK")

    assert "About the section" in self.texts()
    assert frogpilot_variables.SHARE_DATA_NOTICE_NAME in params.get("SeenDescriptions")

  def test_developer_cancel(self):
    self.tap_text("Developer")
    self.tap_text("Cancel")

    assert saved_tuning_level() == (frogpilot_variables.TUNING_LEVELS["ADVANCED"], True)
    assert self.lit() == "ADVANCED"

  def test_developer_switch(self):
    self.tap_text("Developer")
    self.tap_text("Switch")

    assert saved_tuning_level() == (frogpilot_variables.TUNING_LEVELS["DEVELOPER"], True)
    assert self.lit() == "DEVELOPER"

    self.update_toggles()
    self.tap_text("Developer")

    assert gui_app.get_active_widget() == self.layout

  def test_developer_tab(self, mocker):
    params = Params()
    params.put_bool("JoystickDebugMode", True, block=True)

    layout = self.open_settings(mocker)

    assert "Developer" in self.texts()

    params.remove("JoystickDebugMode")
    layout.show_event()

    assert "Developer" not in self.texts()

    self.set_level("DEVELOPER")
    self.render()
    developer_tab = layout._panels[settings.PanelType.DEVELOPER].button_rect
    self.set_level("ADVANCED")
    self.tap(developer_tab.x, developer_tab.y + developer_tab.height - 1)

    assert layout._current_panel == settings.PanelType.FROGPILOT

  def test_developer_tab_switched_off(self, mocker):
    Params().put_bool("SshEnabled", True, block=True)

    self.open_settings(mocker)
    self.tap_text("Developer")
    self.tap_switch("Enable SSH")

    assert not Params().get_bool("SshEnabled")
    assert {"Developer", "Enable SSH"} <= self.texts().keys()

    self.tap_text("Device")

    assert "Developer" not in self.texts()

  def test_device_id(self, mocker):
    self.open_settings(mocker)
    self.tap_text("Software")

    assert "FrogPilot Device ID" not in self.texts()

    Params().put("FrogPilotDongleId", "0123456789abcdef", block=True)
    self.choose("Device", "Software")

    assert {"0123 4567 89ab cdef", "FrogPilot Device ID"} <= self.texts().keys()

  def test_label_brackets(self, mocker):
    for language in multilang.languages.values():
      mocker.patch.object(multilang, "_translations", load_translations(TRANSLATIONS_DIR.joinpath(f"app_{language}.po"))[0])

      assert not set("()（）") & set("".join(self.texts())), language

  def test_language_change(self, mocker):
    mocker.patch.object(multilang, "_translations", multilang._translations | {
      frogpilot_layout.DEVELOPER_LEVEL_WARNING: "Attention<br><br>Danger",
      frogpilot_layout.TUNING_LEVEL_DESCRIPTION: "Explication",
      "Developer (tuning level)": "Développeur",
      "Settings Level": "Niveau",
      "Switch": "Changer",
    })

    self.tap_text("Niveau")

    assert "Explication" in self.texts()

    self.tap_text("Développeur")

    assert {"Attention", "Changer"} <= self.texts().keys()

  def test_levels(self, mocker):
    self.fill_menu(mocker)

    for level, first_screen, page in (
      ("DEVELOPER", {"DRIVING", "SCREEN", "Section"}, {"Group", "MANAGE", "Switched"}),
      ("ADVANCED", {"DRIVING", "Section"}, {"MANAGE", "Switched"}),
      ("STANDARD", {"DRIVING", "Section"}, {"Switched"}),
    ):
      self.set_level(level)

      assert self.texts().keys() & {"DRIVING", "SCREEN", "Section"} == first_screen, level

      self.tap_text("DRIVING")

      assert self.texts().keys() == page, level

      self.layout.go_back()

    self.set_level("MINIMAL")

    assert not self.texts().keys() & {"DRIVING", "SCREEN", "Section"}

  def test_no_toggles_yet(self, mocker):
    self.fill_menu(mocker)

    self.ui_state.frogpilot_toggles = None

    assert "Section" not in self.texts()

    self.ui_state.update()
    self.render()

    assert self.lit() == "ADVANCED"

  def test_number(self, mocker):
    params = Params()
    params.put_bool(SWITCH_KEY, True, block=True)

    self.fill_menu(mocker)
    self.tap_text("DRIVING")

    for stored, button, value in (
      (1.4, "+", 1.45),
      (1.5, "+", 1.5),
      (9.0, "-", 1.45),
      (0.0, "-", 0.0),
    ):
      params.put(NUMBER_KEY, stored, block=True)

      self.tap_text("MANAGE")
      self.tap_text(button)

      assert params.get(NUMBER_KEY) == value, (stored, button)
      assert f"{value:.2f} s" in self.texts(), (stored, button)

      self.layout.go_back()

  def test_number_between_steps(self):
    params = Params()
    params.put(NUMBER_KEY, 45.0, block=True)

    new_number_control(maximum=300, step=30).hide_event()

    assert params.get(NUMBER_KEY) == 45

  def test_number_held(self, mocker):
    clock = mocker.patch.object(frogpilot_number_control, "time").monotonic

    params = Params()
    params.put_bool(SWITCH_KEY, True, block=True)

    self.fill_menu(mocker)
    self.tap_text("DRIVING")

    for stored, button, seconds, values in (
      (0.15, "+", 2.1, (0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.75, 1.0, 1.25, 1.5)),
      (1.5, "-", 0.6, (1.5, 1.45)),
    ):
      clock.return_value = 0.0
      params.put(NUMBER_KEY, stored, block=True)

      self.tap_text("MANAGE")

      position = self.texts()[button]

      self.touch(*position, True)

      shown = []
      for _ in range(round(seconds * gui_app.target_fps)):
        clock.return_value += 1 / gui_app.target_fps
        gui_app._mouse_events = []

        shown += [text for text in self.texts() if text.endswith(" s")]

      self.touch(*position, False)

      assert list(dict.fromkeys(shown)) == [f"{value:.2f} s" for value in values], button

      self.layout.go_back()

      assert params.get(NUMBER_KEY) == values[-1], button

  def test_number_hidden_twice(self):
    params = Params()

    control = new_number_control()
    control._on_click(1)
    control.hide_event()

    params.put(NUMBER_KEY, 0.0, block=True)
    control.hide_event()

    assert params.get(NUMBER_KEY) == 0

  def test_number_left_open(self, mocker):
    clock = mocker.patch.object(frogpilot_number_control, "time").monotonic
    clock.return_value = 0.0

    params = Params()
    params.put(NUMBER_KEY, 1.0, block=True)
    params.put_bool(SWITCH_KEY, True, block=True)

    self.fill_menu(mocker)

    for leave, value in ((self.layout.hide_event, 1.05), (lambda: self.layout._open_page([]), 1.1)):
      self.layout.show_event()
      self.tap_text("DRIVING")
      self.tap_text("MANAGE")

      position = self.texts()["+"]
      self.touch(*position, True)

      clock.return_value += 0.5
      gui_app._mouse_events = []
      self.render()

      leave()

      assert params.get(NUMBER_KEY) == value, value

      self.touch(*position, False)

  def test_number_missed_lift(self, mocker):
    clock = mocker.patch.object(frogpilot_number_control, "time").monotonic
    clock.return_value = 0.0

    params = Params()
    params.put(NUMBER_KEY, 0.0, block=True)
    params.put_bool(SWITCH_KEY, True, block=True)

    self.fill_menu(mocker)
    self.tap_text("DRIVING")
    self.tap_text("MANAGE")

    self.touch(*self.texts()["+"], True)
    gui_app._last_mouse_event = gui_app._last_mouse_event._replace(left_down=False)
    gui_app._mouse_events = []

    clock.return_value = 10.0
    self.render()

    assert "0.00 s" in self.texts()

  def test_number_out_of_range(self):
    params = Params()
    params.put(NUMBER_KEY, 12.0, block=True)

    new_number_control().hide_event()

    assert params.get(NUMBER_KEY) == 10

  def test_number_pressed_again(self, mocker):
    clock = mocker.patch.object(frogpilot_number_control, "time").monotonic
    clock.return_value = 0.0

    params = Params()
    params.put(NUMBER_KEY, 0.0, block=True)
    params.put_bool(SWITCH_KEY, True, block=True)

    self.fill_menu(mocker)
    self.tap_text("DRIVING")
    self.tap_text("MANAGE")

    position = self.texts()["+"]
    self.touch(*position, True)

    clock.return_value = 0.5
    gui_app._mouse_events = []
    self.render()

    assert params.get(NUMBER_KEY) == 0

    self.touch(*position, False, True)
    self.touch(*position, False)

    assert "0.10 s" in self.texts()

  def test_number_warning(self, mocker):
    clock = mocker.patch.object(frogpilot_number_control, "time").monotonic
    clock.return_value = 0.0

    self.open_car_page(mocker, "toyota")
    self.tap_text("MANAGE")

    position = self.texts()["+"]
    self.touch(*position, True)

    clock.return_value = 10.0
    gui_app._mouse_events = []
    self.render()

    self.touch(*position, False)
    self.tap_text("OK")

    assert "Never" in self.texts()

    self.tap_text("+")

    assert "5 s" in self.texts()

  def test_pick_level(self):
    self.tap_text("Standard")
    self.render()

    assert saved_tuning_level() == (frogpilot_variables.TUNING_LEVELS["STANDARD"], True)
    assert self.lit() == "STANDARD"

    self.update_toggles()

    assert self.ui_state.frogpilot_toggles.tuning_level == frogpilot_variables.TUNING_LEVELS["STANDARD"]

  def test_reopened_tab(self):
    closed = self.texts()

    self.tap_text("Settings Level")
    self.tap_text("Developer")
    gui_app.pop_widget()
    self.layout.show_event()

    assert self.texts() == closed
    assert self.lit() == "ADVANCED"

  def test_reset_stats(self, mocker):
    params = Params()
    params.put("FrogPilotStats", {"FrogPilotDrives": 1204, "LaterCount": 5, "StatsMoveId": "move"}, block=True)

    mocker.patch.object(frogpilot_menu, "SECTIONS", MENU_SECTIONS)
    self.layout.show_event()
    self.tap_text("DATA")

    for started in (True, False):
      self.ui_state.started = started

      self.tap_text("RESET")

      assert (gui_app.get_active_widget() == self.layout) == started

    self.tap_text("Reset")

    assert params.get("FrogPilotStats") == {"StatsMoveId": "move"}

    mocker.patch.object(gui_app, "_height", ALL_STATS_HEIGHT)
    self.tap_text("VIEW")

    assert {"--", "0", "0 miles", "0 minutes", "0 minutes (0%)", "0.00 m/s²"} <= self.texts().keys()

  def test_restart(self, mocker):
    params = Params()
    params.put_bool(SWITCH_KEY, True, block=True)

    self.fill_menu(mocker)
    self.tap_text("DRIVING")

    for engaged in (True, False):
      mocker.patch.object(ui_state.UIState, "engaged", engaged)

      self.tap_switch("Switched")

      assert params.get_bool(SWITCH_KEY) == engaged
      assert params.get_bool("OnroadCycleRequested") != engaged

  def test_settings_window(self, mocker):
    Params().put_bool(SWITCH_KEY, True, block=True)

    self.fill_menu(mocker)

    on_close = mocker.Mock()

    layout = self.open_settings(mocker)
    layout.set_callbacks(on_close)

    assert len(layout._panels) == len(settings.PanelType.__members__)

    self.tap_text("FrogPilot")

    assert "Settings Level" in self.texts()

    self.tap_text("DRIVING")
    self.tap_text("MANAGE")
    self.tap_text("← Back")

    assert "Switched" in self.texts()

    self.tap_text("FrogPilot")

    assert "Settings Level" in self.texts()

    self.tap_text("DRIVING")
    layout.hide_event()
    layout.show_event()

    assert "Settings Level" in self.texts()
    assert on_close.call_count == 0

    self.tap_text("← Back")

    assert on_close.call_count == 1

  def test_share_data_switch(self, mocker):
    params = Params()

    self.open_settings(mocker)
    params.put_bool("ShareFrogPilotData", True, block=True)

    self.tap_text("Software")
    self.tap_switch("Help Improve FrogPilot")

    assert not params.get_bool("ShareFrogPilotData")

  def test_share_data_switch_testing_branch(self, mocker):
    params = Params()
    params.put("GitBranch", "FrogPilot-Testing", block=True)
    params.put_bool("ShareFrogPilotData", False, block=True)

    panels = self.open_settings(mocker)._panels
    self.tap_text("Software")
    switch = panels[settings.PanelType.SOFTWARE].instance._share_data_toggle.action_item

    assert switch.get_state()

    self.tap_switch("Help Improve FrogPilot")

    assert switch.get_state()
    assert params.get("ShareFrogPilotData") is False

    self.tap_text("Help Improve FrogPilot")

    assert "This is always on in" in " ".join(self.texts())

  def test_starting_level(self, mocker):
    params = Params()

    self.fill_menu(mocker)
    params.remove("SeenDescriptions")
    params.remove("TuningLevelConfirmed")

    self.open_new_tab(mocker)

    for text in ('"Minimal"', "description"):
      assert text in " ".join(self.texts()), text

      self.tap_text("OK")

    assert saved_tuning_level() == (frogpilot_variables.TUNING_LEVELS["MINIMAL"], True)

    self.update_toggles()

    assert gui_app.get_active_widget() == self.layout
    assert "Section" not in self.texts()
    assert self.lit() == "MINIMAL"

  def test_starting_level_ignition(self, mocker):
    params = Params()
    params.remove("TuningLevelConfirmed")

    self.ui_state.ignition = True

    self.open_new_tab(mocker)

    assert gui_app.get_active_widget() == self.layout
    assert not params.get_bool("TuningLevelConfirmed")

  def test_starting_level_left_open(self, mocker):
    Params().remove("TuningLevelConfirmed")

    self.open_new_tab(mocker)
    gui_app.pop_widget()
    self.layout.show_event()

    assert '"Minimal"' in " ".join(self.texts())

  def test_stats_page(self, mocker):
    Params().put("FrogPilotStats", {
      "CruiseSpeedTimes": {"28.89": 16 * 60 * 60, "29.06": 14 * 60 * 60, "29.17": 12 * 60 * 60, "31.29": 20 * 60 * 60},
      "CurrentMonthsMeters": 500000,
      "FrogPilotMeters": 1609344,
      "LongestDistanceWithoutOverride": 80467,
      "MaxAcceleration": 1.98,
      "Month": 0,
      "PersonalityTimes": {"Later": 60 * 60, "Relaxed": 41 * 60 * 60},
      "StandstillTime": 42 * 60,
      "TotalEvents": {"fcw": 1, "later": 7, "stockAeb": 2},
      "TrackedTime": 512.5 * 60 * 60,
    }, block=True)

    mocker.patch.object(frogpilot_menu, "SECTIONS", MENU_SECTIONS)
    mocker.patch.object(gui_app, "_height", ALL_STATS_HEIGHT)
    self.layout.show_event()
    self.tap_text("DATA")
    self.tap_text("VIEW")

    assert {"0 miles", "3", "41 hours (8%)", "42 minutes (0%)", "65 mph (42 hours)"} <= self.texts().keys()

    self.tap_text("Distance Driven")

    assert any("4%" in text for text in self.texts())

    self.layout.go_back()
    mocker.patch.object(multilang, "_translations", multilang._translations | {",": ".", ".": ","})
    self.ui_state.is_metric = True
    self.tap_text("VIEW")

    assert {"0 km", "1,98 m/s²", "1.609 km", "105 km/h (26 hours)"} <= self.texts().keys()

  def test_switch(self, mocker):
    params = Params()
    params.put(NUMBER_KEY, 1.0, block=True)
    params.put_bool(SWITCH_KEY, True, block=True)

    self.fill_menu(mocker)
    self.tap_text("DRIVING")

    for on in (False, True):
      self.tap_switch("Switched")

      assert params.get(NUMBER_KEY) == 1.0
      assert params.get_bool(SWITCH_KEY) == on

      self.tap_text("MANAGE")

      assert ("Number" in self.texts()) == on

  def test_tap_wide_button(self, mocker):
    draw_button = mocker.patch.object(rl, "draw_rectangle_rounded")
    mocker.patch.object(multilang, "_translations", multilang._translations | {"Developer (tuning level)": "Développeur"})

    self.render()

    button = draw_button.call_args.args[0]
    self.tap(button.x + button.width - 1, button.y + button.height / 2)

    assert gui_app.get_active_widget() != self.layout

  def test_target_branch(self, mocker):
    branches = ["3x-text-size", "FrogPilot", "FrogPilot-Development-1.0", "FrogPilot-Testing", "FrogPilot-Vetting"]

    params = Params()
    params.put("UpdaterAvailableBranches", ",".join(branches), block=True)

    for tested, shown in ((False, branches), (True, ["FrogPilot", "FrogPilot-Testing"])):
      params.put_bool("IsTestedBranch", tested, block=True)

      self.open_settings(mocker)
      self.choose("Software", "SELECT")

      assert gui_app.get_active_widget().options == shown, tested

  def test_toggle_buttons(self, mocker):
    params = Params()
    for key in ("LockDoors", "ToyotaDoors", "UnlockDoors"):
      params.put_bool(key, True, block=True)

    self.open_car_page(mocker, "toyota")
    self.choose("MANAGE", "Unlock")

    assert (params.get_bool("LockDoors"), params.get_bool("UnlockDoors")) == (True, False)

    self.tap_switch("Automatically Lock/Unlock Doors")
    self.choose("Lock", "Unlock")

    assert not params.get_bool("ToyotaDoors")
    assert (params.get_bool("LockDoors"), params.get_bool("UnlockDoors")) == (True, False)

    self.tap_switch("Automatically Lock/Unlock Doors")
    self.choose("Unlock")

    assert params.get_bool("UnlockDoors")

  def test_whole_number(self):
    control = new_number_control()
    control._on_click(1)
    control.hide_event()

    assert Params().get(NUMBER_KEY) == 5

  def test_zero_text(self):
    control = FrogPilotNumberControl(Params(), {"key": NUMBER_KEY, "maximum": 10, "minimum": 0, "step": 5, "unit": " s", "zero_text": "Never"})

    for text in ("Never", "5 s"):
      self.draw_text.reset_mock()
      control.render(rl.Rectangle(0, 0, gui_app.width, 100))

      assert {call.args[1] for call in self.draw_text.call_args_list} == {"+", "-", text}

      control._on_click(1)
