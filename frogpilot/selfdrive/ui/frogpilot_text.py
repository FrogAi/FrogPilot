import os
import pyray as rl
import sys

from openpilot.common.basedir import BASEDIR

MESSAGES = {
  "comma mici": (
    "This version of FrogPilot does not run on the\n" +
    "comma four. To install one that does:\n" +
    "1. Take a photo of these steps.\n" +
    "2. Unplug your device and plug it back in.\n" +
    "3. Right away, keep tapping the screen.\n" +
    "4. Slide to erase all settings and drives.\n" +
    "5. Choose custom software, connect to\n" +
    "Wi-Fi, and enter FrogPilot.download."
  ),
  "comma tizi": (
    "This version of FrogPilot does not run on your comma 3X,\n" +
    "because its processor is newer than this version supports.\n" +
    "To install one that does:\n" +
    "1. Take a photo of these steps.\n" +
    "2. Unplug your device and plug it back in.\n" +
    "3. Right away, keep tapping the screen.\n" +
    "4. Confirm the reset. This erases all settings and drives.\n" +
    "5. Choose Custom Software, connect to Wi-Fi, and enter\n" +
    "testing.FrogPilot.download.\n" +
    "\n" +
    "If this message comes back, start again from step 2 and\n" +
    "tap sooner."
  ),
}

# Each panel's own size, with the letters, line height, and margin comma's own text screen draws
SCREENS = {
  "comma mici": {
    "font_size": 29,
    "height": 240,
    "line_height": 25,
    "margin": 20,
    "width": 536,
  },
  "comma tizi": {
    "font_size": 89,
    "height": 1080,
    "line_height": 80,
    "margin": 50,
    "width": 2160,
  },
}


def main():
  model = sys.argv[1]

  screen = SCREENS[model]

  rl.init_window(screen["width"], screen["height"], "FrogPilot")
  rl.set_target_fps(20)  # UI_FREQ in selfdrive/ui/ui.h

  font = rl.load_font_ex(os.path.join(BASEDIR, "selfdrive/assets/fonts/Inter-Medium.ttf"), screen["font_size"], None, 0)

  while True:
    rl.begin_drawing()
    rl.clear_background(rl.BLACK)

    for i, line in enumerate(MESSAGES[model].splitlines()):
      rl.draw_text_ex(font, line, rl.Vector2(screen["margin"], screen["margin"] + i * screen["line_height"]), screen["font_size"], 0, rl.WHITE)

    rl.end_drawing()


if __name__ == "__main__":
  main()
