import numpy as np
import os

from openpilot.system.ui.lib.application import gui_app

from openpilot.frogpilot.common import frogpilot_paths
from openpilot.frogpilot.system.ui.lib.frogpilot_animation import FrogPilotAnimation, draw_pixels

FADE_TIME = 0.2  # s, a change from one picture to another


class FrogPilotHomeButton:
  def __init__(self):
    self.start_frame = 0

    self.animation = None

    self.pixels = None
    self.previous_pixels = None

    self.bookmarked = FrogPilotAnimation(os.path.join(frogpilot_paths.THEME_DIR, "icons/button_bookmarked.png"))
    self.flag = FrogPilotAnimation(os.path.join(frogpilot_paths.THEME_DIR, "icons/button_flag.png"))
    self.home = FrogPilotAnimation(os.path.join(frogpilot_paths.THEME_DIR, "icons/button_home.png"))

  def draw(self, started, tint, x, y):
    frame = gui_app.frame - self.start_frame

    if not started:
      animation = self.home
    elif self.animation is self.bookmarked and frame < self.bookmarked.plays * self.bookmarked.play_frames:
      animation = self.bookmarked
    else:
      animation = self.flag

    if animation is not self.animation:
      self.play(animation, gui_app.frame)

      frame = 0

    self.pixels = animation.get_canvas(frame)

    mix = (frame + 1) / (FADE_TIME * gui_app.target_fps)

    if mix < 1 and self.previous_pixels is not None:
      mixed_pixels = self.previous_pixels.view(np.uint8) * (1 - mix) + self.pixels.view(np.uint8) * mix
      self.pixels = mixed_pixels.astype(np.uint8).view(np.uint32)

    draw_pixels(self.pixels, x, y, tint)

  def play(self, animation, start_frame):
    self.animation = animation
    self.previous_pixels = self.pixels
    self.start_frame = start_frame

  def reset(self):
    self.animation = None

    self.pixels = None

  def tap(self):
    # A tap is handled after its frame is drawn
    self.play(self.bookmarked, gui_app.frame + 1)
