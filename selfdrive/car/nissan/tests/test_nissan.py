import numpy as np
import pytest

from cereal import car
from openpilot.selfdrive.car.nissan.carcontroller import CarController
from openpilot.selfdrive.car.nissan.carstate import CarState
from openpilot.selfdrive.car.nissan.interface import CarInterface
from openpilot.selfdrive.car.nissan.values import CAR


def sent_angles(v_ego, requests, wheel_angle=0.):
  CI = CarInterface(CarInterface.get_non_essential_params(CAR.NISSAN_LEAF), CarController, CarState)
  CI.update(car.CarControl.new_message(), [])
  CI.CS.out = car.CarState.new_message(steeringAngleDeg=wheel_angle, vEgo=v_ego, vEgoRaw=v_ego)

  # openpilot is off for the first frame, and asks for the angle the wheel is at
  angles = []
  for frame, request in enumerate([wheel_angle, *requests]):
    CC = car.CarControl.new_message(latActive=frame > 0, actuators={"steeringAngleDeg": float(request)})
    angles.append(CI.apply(CC.as_reader(), 0)[0].steeringAngleDeg)

  return np.array(angles)


class TestNissanCarController:
  # the driving model asks for a new angle every 5 frames
  @pytest.mark.parametrize("v_ego, step, max_step", [(5., 0.5, 0.11), (20., 0.1, 0.1)])
  def test_angle_filter(self, v_ego, step, max_step):
    angles = sent_angles(v_ego, step * np.repeat(np.arange(1, 41), 5))

    assert np.max(np.diff(angles)) == pytest.approx(max_step, abs=0.001)

  def test_engage_in_turn(self):
    assert sent_angles(5., [30.] * 10, wheel_angle=30.) == pytest.approx(30.)
