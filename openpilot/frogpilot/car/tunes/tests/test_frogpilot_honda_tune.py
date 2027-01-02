import itertools

from opendbc.car.honda.values import CAR, HondaFlags
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.tests.test_honda_pedal import ACC_HUD_ADDRESS, BRAKE_COMMAND_ADDRESS, HondaCar
from openpilot.opgm.selfdrive.car.tests.test_gm import sent_to

BRAKE_TUNE_CAR = {CAR.HONDA_CIVIC, CAR.HONDA_CRV, CAR.HONDA_PILOT, CAR.HONDA_RIDGELINE}


def sent_brake(car, frames, accel):
  signals = car.decode(sent_to(car.run(frames, accel=accel), BRAKE_COMMAND_ADDRESS)[-1])

  return signals["COMPUTER_BRAKE"] + signals["COMPUTER_BRAKE_HYBRID"]


class TestFrogPilotHondaTune(OpenpilotTestCase):
  @parameterized.expand([
    (-4., 0., 253),
    (-4., 107.8, 251),
    (-3.6, 72., 216),
    (-0.96, 72., 37),
  ])
  def test_brake(self, accel, speed_kph, brake):
    car = HondaCar(CAR.HONDA_CIVIC, pedal=False)
    car.set_speed(speed_kph)

    assert sent_brake(car, 120, accel=accel) == brake

  def test_cars(self):
    nidec_cars = [car for car in CAR if car.config.flags & HondaFlags.NIDEC]

    for candidate, is_release, pedal in itertools.product(nidec_cars, (False, True), (False, True)):
      if candidate.removesuffix("_MODIFIED") in BRAKE_TUNE_CAR and not is_release:
        brake = 66
      else:
        brake = 61

      assert sent_brake(HondaCar(candidate, is_release=is_release, pedal=pedal), 30, accel=-0.48) == brake, (candidate, is_release, pedal)

  # The Odyssey's isn't held back on release builds
  @parameterized.expand([(CAR.HONDA_CIVIC, False, 67.508), (CAR.HONDA_ODYSSEY, True, 69.077)])
  def test_speed_command(self, candidate, is_release, command_kph):
    car = HondaCar(candidate, is_release=is_release, pedal=False)
    car.set_speed(72.)

    (command,) = sent_to(car.run(1, accel=-0.24), ACC_HUD_ADDRESS)

    self.assertAlmostEqual(car.decode(command)["PCM_SPEED"], command_kph, delta=0.01)
