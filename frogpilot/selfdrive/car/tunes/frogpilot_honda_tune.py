from openpilot.common.numpy_fast import interp

COMMA_FULL_BRAKE_ACCEL = 4.8  # m/s^2, what comma's compute_gb_honda_nidec takes a full brake to give
FULL_BRAKE_ACCEL = 4.         # m/s^2, what one really gives. Ridgelines gave 3.2 to 4, Civics 2.6 to 4.5, CR-Vs 3.1 to 3.4, a Pilot 2.2

# https://github.com/commaai/opendbc/pull/4290 makes the same change, and also lowers the Odyssey's integral in longitudinalTuning
ODYSSEY_SPEED_DROP = 1.  # m/s, how far under its own speed it's told to go when asked to slow a little. About halves 21 of 22 Odysseys' swing in a rough model

WIND_BRAKE_FADE_BP = [0.8, 1.]  # Shares of full brake the drag allowance fades out between, picked so the hardest stop sends 251 to 253 of 255 with no jump
WIND_BRAKE_FADE_V = [1., 0.]    # The share of the allowance taken off at each of them


def get_apply_brake(brake, wind_brake):
  return brake - wind_brake * interp(brake, WIND_BRAKE_FADE_BP, WIND_BRAKE_FADE_V)


def get_requested_brake(accel, brake):
  return min(brake + accel / COMMA_FULL_BRAKE_ACCEL - accel / FULL_BRAKE_ACCEL, 1.)
