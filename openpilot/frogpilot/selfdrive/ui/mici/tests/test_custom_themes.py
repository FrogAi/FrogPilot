import os

os.environ["RAYLIB_BACKEND"] = "headless"

import numpy as np
import raylib_nb as rl

from opendbc.car.structs import car
from openpilot.common.test import Mocker
from openpilot.selfdrive.ui.mici.layouts.home import MiciHomeLayout
from openpilot.selfdrive.ui.mici.onroad import model_renderer
from openpilot.selfdrive.ui.mici.onroad.augmented_road_view import AugmentedRoadView, BookmarkIcon
from openpilot.selfdrive.ui.mici.onroad.hud_renderer import HudRenderer
from openpilot.selfdrive.ui.onroad.alert_renderer import Alert, AlertSize
from openpilot.selfdrive.ui.ui_state import ChestnutState, UIState, UIStatus, ui_state
from openpilot.system.ui.lib.application import MouseEvent, MousePos, gui_app

from openpilot.frogpilot.selfdrive.ui.lib import frogpilot_home_button
from openpilot.frogpilot.selfdrive.ui.lib.frogpilot_theme import FrogPilotTheme
from openpilot.frogpilot.selfdrive.ui.mici.onroad.frogpilot_turn_signal_renderer import FrogPilotTurnSignalRenderer
from openpilot.frogpilot.selfdrive.ui.onroad import frogpilot_turn_signal_renderer
from openpilot.frogpilot.selfdrive.ui.tests.test_custom_themes import FPS, ROAD_VIEW, THEME_COLORS, ThemeTestCase, rgba, write_picture

SCREEN = rl.Rectangle(0, 0, gui_app.width, gui_app.height)


class SmallThemeTestCase(ThemeTestCase):
  BIG_UI = False

  def setUp(self):
    super().setUp()

    write_picture(self.theme_dir / "icons_mici/wheel.png", ["B"])
    write_picture(self.theme_dir / "signals_mici/turn_signal.png", ["B" * 100], [(200, 0, 0, ["B" * 100])])
    write_picture(self.theme_dir / "signals_mici/turn_signal_blindspot.png", ["B"])


class TestAugmentedRoadView(SmallThemeTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(ui_state, "chestnut_state", ChestnutState.LOADING)
    mocker.patch.object(ui_state, "nav_destination_set", True)
    mocker.patch.object(ui_state, "navigation_enabled", False)
    mocker.patch.object(ui_state, "started", True)

    ui_state.theme = FrogPilotTheme()

    self.view = AugmentedRoadView()

  def test_draw_order(self, mocker):
    drawn = []

    for name in ("_alert_renderer", "_model_renderer", "_turn_signal_renderer"):
      mocker.patch.object(getattr(self.view, name), "render", side_effect=lambda rect, name=name: drawn.append(name))

    self.drawn(self.view.render, SCREEN)

    assert drawn == ["_model_renderer", "_turn_signal_renderer", "_alert_renderer"]

  def test_in_the_way(self, mocker):
    render_wheel = mocker.patch.object(self.view._hud_renderer, "render_steering_wheel")

    for navigation, signal, ball, chestnut, torque_bar, wheel in ((False, False, True, True, True, True), (False, True, False, False, False, True),
                                                                  (True, False, False, True, True, True), (True, True, False, False, False, False)):
      ui_state.navigation_enabled = navigation
      ui_state.sm.data["carState"] = car.CarState.new_message(leftBlinker=signal)

      self.view._hud_renderer._chestnut_alpha_filter.x = 0
      render_wheel.reset_mock()

      self.drawn(self.view.render, SCREEN)

      shown = (not self.view._confidence_ball._hidden, self.view._hud_renderer._chestnut_alpha_filter.x > 0,
               not self.view._hud_renderer._torque_bar._hidden, render_wheel.called)

      assert shown == (ball, chestnut, torque_bar, wheel), (navigation, signal)


class TestBookmarkIcon(SmallThemeTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(gui_app, "_mouse_events", [])
    mocker.patch.object(ui_state, "started", True)

  def test_swipe(self, mocker):
    mocker.patch.object(frogpilot_home_button, "FADE_TIME", 1 / FPS)

    for distance, after in ((150, "G"), (151, "R")):
      ui_state.theme = FrogPilotTheme()

      icon = BookmarkIcon(mocker.Mock())

      shown = []
      for frame, (x, pressed, released) in enumerate(((500, True, False), (500 - distance, False, False), (500 - distance, False, False),
                                                      (500 - distance, False, True), (500 - distance, False, False))):
        self.set_frame(frame)
        gui_app._mouse_events = [MouseEvent(MousePos(x, 100), 0, pressed, released, not released, 0)]

        shown.append(set(self.drawn(icon.render, SCREEN).values()))

      assert shown == [set(), set(), {"G"}, {"G"}, {after}], distance

  def test_swipe_after_bookmark(self, mocker):
    self.set_frame(0)

    ui_state.theme = FrogPilotTheme()
    ui_state.theme.home_button.tap()

    self.set_frame(1)
    ui_state.theme.home_button.draw(True, rl.WHITE, 0, 0)

    icon = BookmarkIcon(mocker.Mock())

    shown = []
    for frame, (x, pressed) in enumerate(((500, True), (300, False), (300, False)), 2):
      self.set_frame(frame)
      gui_app._mouse_events = [MouseEvent(MousePos(x, 100), 0, pressed, False, True, 0)]

      shown.append(set(self.drawn(icon.render, SCREEN).values()))

    assert shown == [set(), set(), {"G"}]


class TestFrogPilotTurnSignalRenderer(SmallThemeTestCase):
  def setUp(self):
    super().setUp()

    self.get_alert = Mocker(self.addCleanup).patch.object(frogpilot_turn_signal_renderer, "get_alert", return_value=None)

    ui_state.sm.data["carState"] = car.CarState.new_message(leftBlinker=True)
    ui_state.theme = FrogPilotTheme()

    self.renderer = FrogPilotTurnSignalRenderer()

  def visible(self, frame):
    self.set_frame(frame)

    return self.drawn(self.renderer.render, ROAD_VIEW)

  def test_alerts(self):
    bottom = {(ROAD_VIEW.height - 1, "B")}

    for frame, (alert, expected) in enumerate(((None, bottom), (Alert(size=AlertSize.small), bottom),
                                               (Alert(alert_type="preLaneChangeLeft/warning", size=AlertSize.mid), bottom),
                                               (Alert(size=AlertSize.mid), set()))):
      self.get_alert.return_value = alert

      assert {(y, letter) for (_, y), letter in self.visible(frame).items()} == expected, alert

  def test_shown_again(self):
    first, second, shown_again = [min(self.visible(frame)) for frame in (0, 1, 3)]

    assert shown_again == first != second


class TestHudRenderer(SmallThemeTestCase):
  def test_wheel(self, mocker):
    mocker.patch.object(ui_state, "status")
    mocker.patch.object(ui_state.sm, "frame", 0)
    draw_texture = mocker.patch.object(rl, "draw_texture_pro")

    ui_state.theme = FrogPilotTheme()

    for status, too_slow, warning, frames, expected in (
      (UIStatus.DISENGAGED, False, False, 1, {"theme": (255, 255, 255, 81)}),
      (UIStatus.ENGAGED, False, False, 1, {"theme": (255, 255, 255, 255)}),
      (UIStatus.ENGAGED, False, True, 1, {"glow": (255, 255, 255, 85), "stock": (255, 115, 0, 85), "theme": (255, 255, 255, 170)}),
      (UIStatus.ENGAGED, False, True, 100, {"glow": (255, 255, 255, 255), "stock": (255, 115, 0, 255)}),
      (UIStatus.ENGAGED, True, False, 1, {"theme": (216, 219, 217, 255)}),
      (UIStatus.ENGAGED, True, True, 100, {"glow": (255, 255, 255, 255), "stock": (255, 115, 0, 255)}),
      (UIStatus.OVERRIDE, True, False, 1, {"theme": (255, 255, 255, 255)}),
    ):
      mocker.patch.object(UIState, "too_slow_to_steer", too_slow)
      ui_state.status = status

      renderer = HudRenderer()
      renderer.set_wheel_critical_icon(warning)

      names = {renderer._txt_wheel: "stock", renderer._txt_wheel_highlight: "glow", ui_state.theme.wheel: "theme"}

      for _ in range(frames):
        draw_texture.reset_mock()
        renderer.render_steering_wheel(SCREEN)

      drawn = {names[call.args[0]]: rgba(call.args[5]) for call in draw_texture.call_args_list if call.args[5].a}

      assert drawn == expected, (status, too_slow, warning, frames)


class TestMiciHomeLayout(SmallThemeTestCase):
  def test_settings_icon(self, mocker):
    draw_texture = mocker.patch.object(rl, "draw_texture_ex")

    layout = MiciHomeLayout()

    for theme, color in ((None, (255, 255, 255)), (FrogPilotTheme(), THEME_COLORS["Sidebar1"])):
      ui_state.theme = theme

      draw_texture.reset_mock()
      layout._status_bar_layout.render(SCREEN)

      assert rgba(draw_texture.call_args_list[0].args[4]) == (*color, 229), color


class TestModelRenderer(SmallThemeTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(ui_state, "has_longitudinal_control", True)
    mocker.patch.object(ui_state, "status", UIStatus.ENGAGED)
    mocker.patch.object(ui_state.sm, "frame", 0)

    self.draw_polygon = mocker.patch.object(model_renderer, "draw_polygon")

    self.renderer = model_renderer.ModelRenderer()
    self.renderer._lane_line_probs[:] = 0.5
    self.renderer._visible = 0.5

    for points in (*self.renderer._lane_lines[:2], self.renderer._path):
      points.projected_points = np.zeros((4, 2), dtype=np.float32)

  def test_colors(self):
    white = (255, 255, 255)

    for theme, lane_line, path in ((None, (0, 255, 64), white), (FrogPilotTheme(), THEME_COLORS["LaneLines"], THEME_COLORS["Path"])):
      ui_state.theme = theme

      self.draw_polygon.reset_mock()

      self.renderer._draw_lane_lines()
      self.renderer._draw_path()

      assert [rgba(call.args[2]) for call in self.draw_polygon.call_args_list] == [(*white, 63), (*lane_line, 63), (*path, 15)], theme

  def test_path_without_longitudinal(self):
    ui_state.has_longitudinal_control = False

    for theme, expected in ((None, [(13, 248, 122, 51), (114, 255, 92, 44), (114, 255, 92, 0)]),
                            (FrogPilotTheme(), [(*THEME_COLORS["Path"], alpha) for alpha in (100, 64, 12)])):
      ui_state.theme = theme

      self.renderer._draw_path()

      assert [rgba(color) for color in self.draw_polygon.call_args.kwargs["gradient"].colors] == expected, theme
