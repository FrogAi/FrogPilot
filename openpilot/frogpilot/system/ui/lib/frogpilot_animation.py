import bisect
import numpy as np
import raylib_nb as rl
import struct
import zlib

from openpilot.system.ui.lib.application import gui_app


class FrogPilotAnimation:
  def __init__(self, path):
    self.animated = False

    self.plays = 0

    self.play_frames = 0.0

    self.end_frames = []
    self.pictures = []

    self.unpacked_picture = None

    colors = np.full((256, 4), 255, np.uint8)

    for kind, data in read_chunks(path):
      if kind == b"acTL":
        self.animated = True
        self.plays = struct.unpack(">II", data)[1]
      elif kind == b"fcTL":
        width, height, x, y, numerator, denominator = struct.unpack_from(">4xIIIIHH", data)

        self.play_frames += numerator * gui_app.target_fps / denominator
        self.end_frames.append(self.play_frames)
      elif kind == b"fdAT":
        self.pictures.append((width, height, x, y, data[4:]))
      elif kind == b"IDAT" and not self.animated:
        self.pictures.append((self.width, self.height, 0, 0, data))
      elif kind == b"IHDR":
        self.width, self.height = struct.unpack_from(">II", data)
      elif kind == b"PLTE":
        colors[:len(data) // 3, :3] = np.frombuffer(data, np.uint8).reshape(-1, 3)
      elif kind == b"tRNS":
        colors[:len(data), 3] = np.frombuffer(data, np.uint8)

    # rl.cpu.blit takes colors already multiplied by their alpha
    colors[:, :3] = np.rint(colors[:, :3] * (colors[:, 3:] / 255))
    self.palette = colors.view(np.uint32).ravel()

  def draw(self, frame, x, y, mirrored=False, tint=rl.WHITE):
    self.unpack(frame, mirrored)

    draw_pixels(self.pixels, x + self.x, y + self.y, tint)

  def get_canvas(self, frame):
    self.unpack(frame, False)

    height, width = self.pixels.shape

    canvas = np.zeros((self.height, self.width), np.uint32)
    canvas[self.y:self.y + height, self.x:self.x + width] = self.pixels

    return canvas

  def unpack(self, frame, mirrored):
    if self.animated:
      index = bisect.bisect_right(self.end_frames, frame % self.play_frames)
    else:
      index = 0

    if (index, mirrored) != self.unpacked_picture:
      width, height, self.x, self.y, data = self.pictures[index]

      rows = np.frombuffer(zlib.decompress(data), np.uint8).reshape(height, width + 1)[:, 1:]

      if mirrored:
        rows = rows[:, ::-1]
        self.x = self.width - width - self.x

      self.pixels = self.palette.take(rows)
      self.unpacked_picture = (index, mirrored)


def draw_pixels(pixels, x, y, tint):
  height, width = pixels.shape

  rl.cpu.target_raylib()
  rl.cpu.blit(pixels, width, height, pixels.strides[0], False, rl.Rectangle(0, 0, width, height), rl.Rectangle(x, y, width, height),
              rl.Vector2(0, 0), 0.0, tint, False)


def read_chunks(path):
  with open(path, "rb") as f:
    data = f.read()

  position = 8

  while position < len(data):
    length, kind = struct.unpack_from(">I4s", data, position)

    yield kind, data[position + 8:position + 8 + length]

    position += length + 12
