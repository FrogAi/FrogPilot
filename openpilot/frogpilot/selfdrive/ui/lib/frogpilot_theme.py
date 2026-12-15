import json
import os
import raylib_nb as rl

from openpilot.system.ui.lib.application import gui_app

from openpilot.frogpilot.common import frogpilot_paths
from openpilot.frogpilot.selfdrive.ui.lib.frogpilot_home_button import FrogPilotHomeButton
from openpilot.frogpilot.system.ui.lib.frogpilot_animation import FrogPilotAnimation


class FrogPilotTheme:
  def __init__(self):
    with open(os.path.join(frogpilot_paths.THEME_DIR, "colors/colors.json")) as f:
      self.colors = json.load(f)

    path_color = self.get_color("Path", self.colors["Path"]["alpha"])

    self.path_colors = [path_color, rl.fade(path_color, 0.5), rl.fade(path_color, 0.1)]

    if gui_app.big_ui():
      signals_dir = os.path.join(frogpilot_paths.THEME_DIR, "signals")

      self.settings_button = FrogPilotAnimation(os.path.join(frogpilot_paths.THEME_DIR, "icons/button_settings.png"))
    else:
      signals_dir = os.path.join(frogpilot_paths.THEME_DIR, "signals_mici")

      self.wheel = gui_app.texture(os.path.join(frogpilot_paths.THEME_DIR, "icons_mici/wheel.png"))

    self.turn_signal = FrogPilotAnimation(os.path.join(signals_dir, "turn_signal.png"))
    self.turn_signal_blindspot = FrogPilotAnimation(os.path.join(signals_dir, "turn_signal_blindspot.png"))

    self.home_button = FrogPilotHomeButton()

  def get_color(self, name, alpha):
    color = self.colors[name]

    return rl.Color(color["red"], color["green"], color["blue"], alpha)
