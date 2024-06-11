import math

from openpilot.selfdrive.car import ACCELERATION_DUE_TO_GRAVITY


def get_accel_due_to_pitch(pitch):
  return ACCELERATION_DUE_TO_GRAVITY * math.sin(pitch)
