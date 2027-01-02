from openpilot.common.test import OpenpilotTestCase

from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_COMMAND_ADDRESS, decode, pedal_car, sent_to


def pedal_commands(car, frames):
  return sent_to(car.run(frames, accel=0.5, enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS)


class TestGMPedalFault(OpenpilotTestCase):
  def test_no_gas(self):
    faulted_car = pedal_car()
    faulted_car.v_ego = 20.
    pedal_commands(faulted_car, 200)

    faulted_car.set_signals("GAS_SENSOR", STATE=1)
    commands = pedal_commands(faulted_car, 40)

    assert len(commands) == 10

    for command in commands:
      assert not any(command[2][:4]), command[0]

    faulted_car.set_signals("GAS_SENSOR", STATE=0)

    new_car = pedal_car()
    new_car.v_ego = 20.

    (command,) = pedal_commands(faulted_car, 1)
    (new_command,) = pedal_commands(new_car, 1)

    assert decode(command)["GAS_COMMAND"] == decode(new_command)["GAS_COMMAND"]


class TestGMPedalLog(OpenpilotTestCase):
  def test_sent_gas(self):
    car = pedal_car()
    car.v_ego = 10.

    (command,) = pedal_commands(car, 1)

    self.assertAlmostEqual(car.actuators_output.gas, decode(command)["GAS_COMMAND"] / 255., places=3)
