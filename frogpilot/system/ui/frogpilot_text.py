#!/usr/bin/env python3
# ruff: noqa: ISC002
import pyray as rl
import signal
import sys
from importlib.resources import as_file

from openpilot.system.ui.lib.application import FONT_DIR, gui_app

if gui_app.big_ui():
  MARGIN = 50
  FONT_SIZE = 72
  LINE_HEIGHT = 80
else:
  MARGIN = 20
  FONT_SIZE = 25
  LINE_HEIGHT = 25

TEXTS = {
  "agnos_update": (
    "Installing the operating system\n"
    "FrogPilot needs\n"
    "\n"
    "It downloads about 1 GB and can take a while.\n"
    "Keep the device powered and online.\n"
    "When it's done, the device restarts\n"
    "and FrogPilot starts.\n"
    "If it fails, it restarts and tries again."
  ),
  "unsupported_processor": (
    "FrogPilot does not support this comma 3X\n"
    "\n"
    "This device has a newer processor. FrogPilot needs an older\n"
    "version of the operating system, made before that processor\n"
    "was supported. This does not mean the device is faulty.\n"
    "\n"
    "To use it with openpilot, comma's own driving software, open\n"
    "flash.comma.ai on a computer and reset the device. This\n"
    "erases its drives and settings. Then install openpilot from\n"
    "the device's setup screen."
  ),
}


def main():
  rl.init_window(0, 0, "")

  with as_file(FONT_DIR) as fspath:
    font = rl.load_font_ex((fspath / "Inter-Medium.ttf").as_posix(), FONT_SIZE, None, 0)

  rl.begin_drawing()
  rl.clear_background(rl.BLACK)

  for i, line in enumerate(TEXTS[sys.argv[1]].split("\n")):
    rl.draw_text_ex(font, line, rl.Vector2(MARGIN, MARGIN + i * LINE_HEIGHT), FONT_SIZE, 0, rl.WHITE)

  rl.end_drawing()

  signal.pause()


if __name__ == "__main__":
  main()
