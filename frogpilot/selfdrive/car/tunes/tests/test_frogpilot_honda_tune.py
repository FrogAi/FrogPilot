import itertools
import pytest

from parameterized import parameterized

from openpilot.selfdrive.car.honda.values import CAR, HondaFlags

from openpilot.frogpilot.selfdrive.car.tests.test_honda_pedal import ACC_HUD_ADDRESS, BRAKE_COMMAND_ADDRESS, HondaCar
from openpilot.opgm.selfdrive.car.tests.test_gm import sent_to

BRAKE_TUNE_CAR = {CAR.HONDA_CIVIC, CAR.HONDA_CRV, CAR.HONDA_PILOT, CAR.HONDA_RIDGELINE}


def sent_brake(honda_car, frames, accel):
  signals = honda_car.decode(sent_to(honda_car.run(frames, accel=accel), BRAKE_COMMAND_ADDRESS)[-1])

  return signals["COMPUTER_BRAKE"] + signals.get("COMPUTER_BRAKE_HYBRID", 0)


class TestFrogPilotHondaTune:
  @parameterized.expand([
    (-4., 0., 253),
    (-4., 107.8, 251),
    (-3.6, 72., 216),
    (-0.96, 72., 37),
  ])
  def test_brake(self, accel, speed_kph, brake):
    honda_car = HondaCar(CAR.HONDA_CIVIC, pedal=False)
    honda_car.set_speed(speed_kph)

    assert sent_brake(honda_car, 120, accel=accel) == brake

  def test_cars(self):
    nidec_cars = [candidate for candidate in CAR if candidate.config.flags & HondaFlags.NIDEC]

    for candidate, is_release, pedal in itertools.product(nidec_cars, (False, True), (False, True)):
      if candidate.removesuffix("_MODIFIED") in BRAKE_TUNE_CAR and not is_release:
        brake = 66
      else:
        brake = 61

      assert sent_brake(HondaCar(candidate, is_release=is_release, pedal=pedal), 30, accel=-0.48) == brake, (candidate, is_release, pedal)

  # The Odyssey's isn't held back on release builds
  @parameterized.expand([(CAR.HONDA_CIVIC, False, 67.508), (CAR.HONDA_ODYSSEY, True, 69.077)])
  def test_speed_command(self, candidate, is_release, command_kph):
    honda_car = HondaCar(candidate, is_release=is_release, pedal=False)
    honda_car.set_speed(72.)

    (command,) = sent_to(honda_car.run(1, accel=-0.24), ACC_HUD_ADDRESS)

    assert honda_car.decode(command)["PCM_SPEED"] == pytest.approx(command_kph, abs=0.01)
