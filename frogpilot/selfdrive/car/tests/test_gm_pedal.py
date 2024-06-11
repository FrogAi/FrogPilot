import pytest

from openpilot.selfdrive.car.gm.values import CAR

from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_COMMAND_ADDRESS, GMCar, decode, sent_to


def pedal_commands(gm_car, frames):
  return sent_to(gm_car.run(frames, accel=0.5, enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS)


class TestGMOnePedalDriving:
  def test_mode(self):
    gm_car = GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True)

    for active in (0, 1):
      gm_car.set_signals("EVDriveMode", SinglePedalModeActive=active)
      gm_car.read()

      assert gm_car.CI.CS.fp_ret.singlePedalMode == active


class TestGMPedalFault:
  def test_no_gas(self):
    faulted_car = GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True)
    faulted_car.v_ego = 20.
    pedal_commands(faulted_car, 200)

    faulted_car.set_signals("GAS_SENSOR", STATE=1)
    commands = pedal_commands(faulted_car, 40)

    assert len(commands) == 10

    for command in commands:
      assert not any(command[2][:4]), command[0]

    faulted_car.set_signals("GAS_SENSOR", STATE=0)

    new_car = GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True)
    new_car.v_ego = 20.

    (command,) = pedal_commands(faulted_car, 1)
    (new_command,) = pedal_commands(new_car, 1)

    assert decode(command)["GAS_COMMAND"] == decode(new_command)["GAS_COMMAND"]


class TestGMPedalLog:
  def test_sent_gas(self):
    gm_car = GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True)
    gm_car.v_ego = 10.

    (command,) = pedal_commands(gm_car, 1)

    assert gm_car.actuators.gas == pytest.approx(decode(command)["GAS_COMMAND"] / 255., abs=0.0005)
