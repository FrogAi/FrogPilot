import os

os.environ["RAYLIB_BACKEND"] = "headless"

import json
import numpy as np
import raylib_nb as rl
import struct
import sys
import tempfile
import time
import wave
import zlib

import openpilot.cereal.messaging as messaging

from pathlib import Path
from unittest import mock

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.test import Mocker, OpenpilotTestCase
from openpilot.selfdrive.ui import soundd
from openpilot.selfdrive.ui.layouts import sidebar
from openpilot.selfdrive.ui.onroad import model_renderer
from openpilot.selfdrive.ui.onroad.alert_renderer import Alert, AlertRenderer, AlertSize
from openpilot.selfdrive.ui.onroad.augmented_road_view import AugmentedRoadView
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import MousePos, gui_app

from openpilot.frogpilot.common import frogpilot_paths
from openpilot.frogpilot.selfdrive.ui.lib import frogpilot_home_button
from openpilot.frogpilot.selfdrive.ui.lib.frogpilot_theme import FrogPilotTheme
from openpilot.frogpilot.selfdrive.ui.onroad import frogpilot_turn_signal_renderer
from openpilot.frogpilot.system.ui.lib.frogpilot_animation import FrogPilotAnimation
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import WindowTestCase

AudibleAlert = log.SelfdriveState.AudibleAlert
PandaType = log.PandaState.PandaType
ThermalStatus = log.DeviceState.ThermalStatus

FPS = 20

COLORS = {
  ".": (255, 255, 255, 0),
  "B": (0, 0, 255, 255),
  "G": (0, 255, 0, 255),
  "R": (255, 0, 0, 255),
}
THEME_COLORS = {
  "LaneLines": (10, 20, 30),
  "LeadMarker": (40, 50, 60),
  "Path": (70, 80, 90),
  "Sidebar1": (100, 110, 120),
  "Sidebar2": (130, 140, 150),
  "Sidebar3": (160, 170, 180),
}

HOME_BTN = rl.Rectangle(10, 20, 2, 1)
ROAD_VIEW = rl.Rectangle(40, 0, 80, 240)

SHIPPED_THEME_DIR = frogpilot_paths.THEME_DIR


def new_chunk(kind, data):
  return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def pack_rows(rows):
  return zlib.compress(b"".join(bytes([0, *(list(COLORS).index(letter) for letter in row)]) for row in rows))


def rgba(color):
  return color.r, color.g, color.b, color.a


def write_picture(path, still, pictures=(), plays=0):
  chunks = [new_chunk(b"IHDR", struct.pack(">IIBBBBB", len(still[0]), len(still), 8, 3, 0, 0, 0))]

  if pictures:
    chunks.append(new_chunk(b"acTL", struct.pack(">II", len(pictures), plays)))

  chunks.append(new_chunk(b"PLTE", bytes(value for color in COLORS.values() for value in color[:3])))
  chunks.append(new_chunk(b"tRNS", bytes(color[3] for color in COLORS.values())))
  chunks.append(new_chunk(b"IDAT", pack_rows(still)))

  for i, (milliseconds, x, y, rows) in enumerate(pictures):
    chunks.append(new_chunk(b"fcTL", struct.pack(">IIIIIHHBB", 2 * i, len(rows[0]), len(rows), x, y, milliseconds, 1000, 1, 0)))
    chunks.append(new_chunk(b"fdAT", struct.pack(">I", 2 * i + 1) + pack_rows(rows)))

  path.parent.mkdir(exist_ok=True)
  path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(chunks) + new_chunk(b"IEND", b""))


class ThemeTestCase(WindowTestCase):
  BIG_UI = True

  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(gui_app, "_frame", 0)
    mocker.patch.object(gui_app, "_target_fps", FPS)
    mocker.patch.object(gui_app, "big_ui", return_value=self.BIG_UI)
    mocker.patch.object(ui_state, "_started_frame", -1)
    mocker.patch.object(ui_state, "theme", None)
    mocker.patch.object(ui_state.sm, "data", dict(ui_state.sm.data))

    self.theme_dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
    mocker.patch.object(frogpilot_paths, "THEME_DIR", str(self.theme_dir))

    for name, letter, plays in (("bookmarked", "R", 1), ("flag", "G", 0), ("home", "B", 0)):
      write_picture(self.theme_dir / f"icons/button_{name}.png", [".."], [(300, 0, 0, [letter]), (300, 0, 0, [letter * 2])], plays)

    write_picture(self.theme_dir / "icons/button_settings.png", ["GR"])
    write_picture(self.theme_dir / "signals/turn_signal.png", ["R" * 100], [(200, 0, 0, ["R" * 100])])
    write_picture(self.theme_dir / "signals/turn_signal_blindspot.png", [".."], [(50, 0, 0, ["BG"]), (50, 0, 0, ["GB"])])

    (self.theme_dir / "colors").mkdir()
    (self.theme_dir / "colors/colors.json").write_text(json.dumps({
      name: {"red": red, "green": green, "blue": blue, "alpha": 200} for name, (red, green, blue) in THEME_COLORS.items()
    }))

  def drawn(self, draw, *args):
    letters = {color[:3]: letter for letter, color in COLORS.items()}

    rl.begin_drawing()
    rl.clear_background(rl.BLACK)

    draw(*args)

    screen = rl.cpu.screen()[::-1, :, :3]

    pixels = {(x, y): letters.get(tuple(screen[y, x].tolist()), tuple(screen[y, x].tolist())) for y, x in np.argwhere(screen.any(axis=2)).tolist()}

    rl.end_drawing()

    return pixels

  def set_frame(self, frame):
    gui_app._frame = 100 + frame


class TestAugmentedRoadView(ThemeTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(ui_state, "started", True)

    self.get_alert = mocker.patch.object(frogpilot_turn_signal_renderer, "get_alert", return_value=None)

    self.view = AugmentedRoadView()

    ui_state.sm.data["carState"] = car.CarState.new_message(leftBlinker=True)

  def draw_view(self, frame):
    self.set_frame(frame)
    self.drawn(self.view.render, rl.Rectangle(0, 0, gui_app.width, gui_app.height))

  def test_draw_order(self, mocker):
    drawn = []

    for name in ("_hud_renderer", "_turn_signal_renderer", "alert_renderer", "driver_state_renderer", "model_renderer"):
      mocker.patch.object(getattr(self.view, name), "render", side_effect=lambda rect, name=name: drawn.append(name))

    self.draw_view(0)

    assert drawn == ["model_renderer", "_turn_signal_renderer", "_hud_renderer", "alert_renderer", "driver_state_renderer"]

  def test_driver_icon(self, mocker):
    render_icon = mocker.patch.object(self.view.driver_state_renderer, "render")

    for case, theme, alert, shown in (("signal", FrogPilotTheme(), None, False),
                                      ("medium alert", FrogPilotTheme(), Alert(size=AlertSize.mid), True),
                                      ("setting off", None, None, True)):
      self.get_alert.return_value = alert
      ui_state.theme = theme
      render_icon.reset_mock()

      self.draw_view(0)

      assert render_icon.called == shown, case

  def test_shown_again(self, mocker):
    draw = mocker.patch.object(FrogPilotAnimation, "draw")

    ui_state.theme = FrogPilotTheme()

    for frame in range(3):
      self.draw_view(frame)

    self.view.hide_event()
    self.view.show_event()
    self.draw_view(3)

    first, second, _, shown_again = [call.args[1] for call in draw.call_args_list]

    assert shown_again == first != second


class TestFrogPilotAnimation(ThemeTestCase):
  def test_animation(self):
    path = self.theme_dir / "animation.png"
    write_picture(path, ["BBBB", "BBBB", "BBBB"], [(50, 1, 0, ["RG"]), (100, 0, 1, ["BR", ".G"])], plays=3)

    animation = FrogPilotAnimation(path)

    assert animation.plays == 3

    first = {(11, 20): "R", (12, 20): "G"}
    second = {(10, 21): "B", (11, 21): "R", (11, 22): "G"}

    for frame, expected in enumerate((first, second, second, first)):
      assert self.drawn(animation.draw, frame, 10, 20) == expected, frame
      assert self.drawn(animation.draw, frame, 10, 20, True) == {(23 - x, y): letter for (x, y), letter in expected.items()}, frame

  def test_still(self):
    path = self.theme_dir / "still.png"
    write_picture(path, ["R.", "GB"])

    still = FrogPilotAnimation(path)

    assert self.drawn(still.draw, 7, 10, 20) == {(10, 20): "R", (10, 21): "G", (11, 21): "B"}
    assert self.drawn(still.draw, 7, 10, 20, True) == {(11, 20): "R", (11, 21): "G", (10, 21): "B"}


class TestFrogPilotTurnSignalRenderer(ThemeTestCase):
  def setUp(self):
    super().setUp()

    self.road_view = ROAD_VIEW

    self.get_alert = Mocker(self.addCleanup).patch.object(frogpilot_turn_signal_renderer, "get_alert", return_value=None)

  def new_renderer(self):
    ui_state.theme = FrogPilotTheme()

    return frogpilot_turn_signal_renderer.FrogPilotTurnSignalRenderer()

  def visible(self, renderer, frame, left=False, right=False, left_blindspot=False, right_blindspot=False):
    self.set_frame(frame)

    ui_state.sm.data["carState"] = car.CarState.new_message(leftBlindspot=left_blindspot, leftBlinker=left, rightBlindspot=right_blindspot,
                                                            rightBlinker=right)

    # The road view cuts off what's outside it
    def render():
      rl.begin_scissor_mode(int(self.road_view.x), int(self.road_view.y), int(self.road_view.width), int(self.road_view.height))
      renderer.render(self.road_view)
      rl.end_scissor_mode()

    return self.drawn(render)

  def test_alerts(self, mocker):
    bottom = ROAD_VIEW.height - 1
    lift = ROAD_VIEW.height - AlertRenderer._get_alert_rect(mocker.Mock(), ROAD_VIEW, AlertSize.small).y

    small_alert = Alert(size=AlertSize.small)

    for start_alert, steps in ((None, ((None, 0), (small_alert, 0.2), (small_alert, 0.4), (small_alert, 0.6), (small_alert, 0.8), (small_alert, 1),
                                       (small_alert, 1), (None, 0.8), (None, 0.6), (None, 0.4), (None, 0.2), (None, 0), (None, 0))),
                               (small_alert, ((small_alert, 1),))):
      renderer = self.new_renderer()

      self.get_alert.return_value = start_alert
      self.visible(renderer, 0, left=True)

      for frame, (alert, lifted) in enumerate(steps, 1):
        self.get_alert.return_value = alert

        assert {y for _, y in self.visible(renderer, frame, left=True)} == {round(bottom - lift * lifted)}, (start_alert, frame)

    self.get_alert.return_value = Alert(size=AlertSize.mid)

    assert not self.visible(renderer, 2, left=True)

  def test_blindspot(self):
    for left in (False, True):
      renderer = self.new_renderer()

      for frame, same_side, other_side, expected in ((0, False, False, ""), (1, False, False, "R" * 25), (2, True, False, "BG"), (3, True, False, "GB"),
                                                     (4, False, False, ""), (5, False, False, "R" * 25), (6, False, True, "R" * 50)):
        if left:
          shown = self.visible(renderer, frame, left=True, left_blindspot=same_side, right_blindspot=other_side)
          columns = range(120 - len(expected), 120)
        else:
          shown = self.visible(renderer, frame, right=True, left_blindspot=other_side, right_blindspot=same_side)
          columns = range(39 + len(expected), 39, -1)

        assert shown == {(x, 239): letter for x, letter in zip(columns, expected, strict=True)}, (frame, left)

  def test_crossing(self):
    for case, still, milliseconds, positions in (("narrow", "R" + "." * 18 + "B", 200,
                                                  {0: {}, 1: {95: "R", 114: "B"}, 3: {45: "R", 64: "B"}, 4: {}, 5: {95: "R", 114: "B"}}),
                                                 ("still", "R" + "." * 98 + "B", 0, {0: {}, 10: {75: "R"}, 30: {84: "B"}, 40: {}, 50: {75: "R"}}),
                                                 ("wide", "R" + "." * 98 + "B", 200,
                                                  {0: {}, 1: {95: "R"}, 3: {45: "R"}, 4: {119: "B"}, 5: {94: "B", 95: "R"}})):
      pictures = []

      if milliseconds:
        pictures.append((milliseconds, 0, 0, [still]))

      write_picture(self.theme_dir / "signals/turn_signal.png", [still], pictures)

      for left in (False, True):
        renderer = self.new_renderer()

        for frame, expected in positions.items():
          if not left:
            expected = {159 - x: letter for x, letter in expected.items()}

          shown = {x: letter for (x, _), letter in self.visible(renderer, frame, left, not left).items()}

          assert shown == expected, (case, frame, left)

  def test_new_drive(self, mocker):
    renderer = self.new_renderer()

    # The last carState is from the drive before
    mocker.patch.object(ui_state, "_started_frame", 0)

    for frame in range(2):
      assert not self.visible(renderer, frame, left=True), frame

  def test_no_signal(self):
    renderer = self.new_renderer()

    for frame, left, right, expected in ((0, True, False, 0), (1, True, False, 25), (2, False, False, 0), (3, True, True, 0), (4, True, True, 0)):
      assert len(self.visible(renderer, frame, left, right)) == expected, frame

  def test_shipped_theme(self, mocker):
    mocker.patch.object(frogpilot_paths, "THEME_DIR", SHIPPED_THEME_DIR)

    crossing = FrogPilotAnimation(os.path.join(SHIPPED_THEME_DIR, "signals/turn_signal.png"))

    self.road_view = rl.Rectangle(ROAD_VIEW.x, ROAD_VIEW.y, ROAD_VIEW.width, crossing.height)

    for left, edge in ((False, 40), (True, 119)):
      renderer = self.new_renderer()

      for frame in range(FPS // 2 + 1):
        distances = {abs(x - edge) for x, _ in self.visible(renderer, frame, left, not left)}

        if distances:
          break

      assert 0 < frame / FPS <= 0.2, (frame, left)
      assert min(distances) == 0 and max(distances) < crossing.width / crossing.play_frames, left


class TestModelRenderer(ThemeTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(ui_state, "has_longitudinal_control", True)

    self.renderer = model_renderer.ModelRenderer()
    self.renderer.set_rect(rl.Rectangle(0, 0, 100, 100))

    self.renderer._lane_line_probs[:] = 0.5
    self.renderer._lead_vehicles = [model_renderer.LeadVehicle(chevron=[(0, 0)], fill_alpha=150, glow=[(0, 0)])]

    for points in (self.renderer._lane_lines[0], self.renderer._path, self.renderer._road_edges[0]):
      points.projected_points = np.array([[40, 90], [45, 60], [55, 60], [60, 90]], dtype=np.float32)

  def path_colors(self, acceleration):
    self.renderer._acceleration_x = np.full(2, acceleration, dtype=np.float32)
    self.renderer._update_path_gradient()

    return [rgba(color) for color in self.renderer._path_gradient.colors]

  def test_colors(self, mocker):
    draw_polygon = mocker.patch.object(model_renderer, "draw_polygon")
    draw_triangle_fan = mocker.patch.object(rl, "draw_triangle_fan")

    for theme, lane_line, path, lead in ((None, (255, 255, 255, 127), (255, 255, 255, 30), (201, 34, 49, 150)),
                                         (FrogPilotTheme(), (*THEME_COLORS["LaneLines"], 127), (*THEME_COLORS["Path"], 30),
                                          (*THEME_COLORS["LeadMarker"], 150))):
      ui_state.theme = theme

      draw_polygon.reset_mock()
      draw_triangle_fan.reset_mock()

      self.renderer._draw_lane_lines()
      self.renderer._draw_path()
      self.renderer._draw_lead_indicator()

      assert [rgba(call.args[2]) for call in draw_polygon.call_args_list] == [lane_line, (255, 0, 0, 255), path]
      assert [rgba(call.args[2]) for call in draw_triangle_fan.call_args_list] == [(218, 202, 37, 255), lead]

  def test_path_acceleration(self):
    theme = FrogPilotTheme()

    for acceleration, stock_share in ((-1, 1), (0, 0), (0.25, 0.375), (1, 1)):
      ui_state.theme = None
      stock_colors = self.path_colors(acceleration)

      ui_state.theme = theme

      expected = [(*(round(themed + (stock - themed) * stock_share) for themed, stock in zip(THEME_COLORS["Path"], color[:3], strict=True)), color[3])
                  for color in stock_colors]

      assert self.path_colors(acceleration) == expected, acceleration

  def test_path_without_longitudinal(self, mocker):
    draw_polygon = mocker.patch.object(model_renderer, "draw_polygon")

    ui_state.has_longitudinal_control = False
    ui_state.theme = FrogPilotTheme()

    self.renderer._draw_path()

    gradient = draw_polygon.call_args.kwargs["gradient"]

    assert [rgba(color) for color in gradient.colors] == [(*THEME_COLORS["Path"], alpha) for alpha in (200, 127, 25)]
    assert gradient.stops == [0.0, 0.5, 1.0]


class TestSidebar(ThemeTestCase):
  def setUp(self):
    super().setUp()

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(sidebar, "HOME_BTN", HOME_BTN)
    mocker.patch.object(ui_state, "started", True)

    ui_state.theme = FrogPilotTheme()

    self.on_flag = mocker.Mock()

    self.sidebar = sidebar.Sidebar()
    self.sidebar.set_callbacks(on_flag=self.on_flag)

  def shown(self, frame):
    self.set_frame(frame)

    pixels = self.drawn(self.sidebar._draw_buttons, rl.Rectangle(0, 0, sidebar.SIDEBAR_WIDTH, gui_app.height))

    return [pixels[x, 20] for x in (10, 11) if (x, 20) in pixels]

  def tap(self):
    self.sidebar._handle_mouse_release(MousePos(HOME_BTN.x + 1, HOME_BTN.y))

  def test_boxes(self, mocker):
    mocker.patch.object(ui_state, "panda_type")
    mocker.patch.object(ui_state.sm, "updated", {"deviceState": True})
    draw_box = mocker.patch.object(rl, "draw_rectangle_rounded")

    themed = [(*THEME_COLORS[name], 255) for name in ("Sidebar1", "Sidebar2", "Sidebar3")]

    good = (ThermalStatus.ok, PandaType.tres, time.monotonic_ns())
    warning = (ThermalStatus.overheated, PandaType.unknown, 0)

    for case, theme, (temperature, panda, last_ping), expected in (("good", ui_state.theme, good, themed),
                                                                   ("setting off", None, good, [(255, 255, 255, 255)] * 3),
                                                                   ("warning", ui_state.theme, warning,
                                                                    [(201, 34, 49, 255), (201, 34, 49, 255), (218, 202, 37, 255)])):
      ui_state.panda_type = panda
      ui_state.sm.data["deviceState"] = log.DeviceState.new_message(lastAthenaPingTime=last_ping, thermalStatus=temperature)
      ui_state.theme = theme

      draw_box.reset_mock()
      self.sidebar._update_state()
      self.sidebar._draw_metrics(rl.Rectangle(0, 0, sidebar.SIDEBAR_WIDTH, gui_app.height))

      assert [rgba(call.args[3]) for call in draw_box.call_args_list] == expected, case

  def test_fade(self):
    ui_state.started = False
    self.shown(0)

    ui_state.started = True

    assert [self.shown(frame) for frame in range(1, 5)] == [[(0, 63, 191)], [(0, 127, 127)], [(0, 191, 63)], ["G"]]

    self.tap()

    assert self.shown(5) == [(63, 191, 0)]

    # The sidebar opens again after the drive
    ui_state.started = False

    assert self.shown(100) == [(47, 143, 63)]

  def test_setting_off(self, mocker):
    draw_texture = mocker.patch.object(rl, "draw_texture_ex")

    for theme, expected in ((ui_state.theme, []), (None, [self.sidebar._settings_img, self.sidebar._flag_img])):
      ui_state.theme = theme

      self.shown(0)

      assert [call.args[0] for call in draw_texture.call_args_list] == expected

  def test_tap(self, mocker):
    mocker.patch.object(frogpilot_home_button, "FADE_TIME", 1 / FPS)

    self.shown(0)
    self.tap()

    assert [self.shown(frame) for frame in (6, 7)] == [["R"], ["R", "R"]]

    self.tap()

    assert [self.shown(frame) for frame in (13, 14, 20)] == [["R"], ["R", "R"], ["G"]]
    assert self.on_flag.call_count == 2


class TestSoundd(OpenpilotTestCase):
  def test_setting(self, mocker):
    settings = [None, True, False]
    themed = []

    theme_dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
    (theme_dir / "sounds").mkdir()

    for name in ("disengage", "engage", "warning"):
      with wave.open(str(theme_dir / f"sounds/{name}.wav"), "wb") as f:
        f.setparams((1, 2, soundd.SAMPLE_RATE, 0, "NONE", ""))
        f.writeframes(np.full(100, 2 ** 14, np.int16).tobytes())

    self.enterContext(mock.patch.dict(sys.modules, sounddevice=mocker.Mock()))
    mocker.patch.object(frogpilot_paths, "THEME_DIR", str(theme_dir))
    mocker.patch.object(soundd.micd, "patch_sounddevice")

    player = soundd.Soundd()
    mocker.patch.object(player, "get_stream")

    pm = messaging.PubMaster(["frogpilotToggles"])

    def keep_time():
      sounds = []
      for sound in (AudibleAlert.disengage, AudibleAlert.engage, AudibleAlert.prompt):
        player.update_alert(sound)
        sounds.append(bool((player.get_sound_data(100) == 0.5 * player.current_volume).all()))

      themed.append(sounds)

      if len(themed) == len(settings):
        raise KeyboardInterrupt

      msg = messaging.new_message("frogpilotToggles", valid=True)
      msg.frogpilotToggles.toggles = json.dumps({"custom_themes": settings[len(themed)]})

      pm.send("frogpilotToggles", msg)

    mocker.patch.object(soundd, "Ratekeeper").return_value.keep_time = keep_time

    with self.assertRaises(KeyboardInterrupt):
      player.soundd_thread()

    assert themed == [[False, False, False], [True, True, False], [False, False, False]]
