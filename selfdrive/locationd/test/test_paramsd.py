import numpy as np
import pytest

from cereal import car, log
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR
from openpilot.selfdrive.locationd.models.car_kf import States
from openpilot.selfdrive.locationd.paramsd import ParamsLearner

GearShifter = car.CarState.GearShifter


def drive(learner, seconds, gear, v_ego, yaw_rate=0.):
  location = log.LiveLocationKalman.new_message(posenetOK=True, sensorsOK=True)
  location.angularVelocityCalibrated = {"std": [0.01, 0.01, 0.01], "valid": False, "value": [0., 0., yaw_rate]}
  location.angularVelocityDevice = {"valid": True}
  location.orientationNED = {"std": [0.01, 0.01, 0.01], "value": [0., 0., 0.]}

  for t in np.arange(0., seconds, 0.05):
    learner.handle_log(t, "carState", car.CarState.new_message(gearShifter=gear, steeringAngleDeg=2., vEgo=v_ego))
    learner.handle_log(t, "liveLocationKalman", location)


@pytest.fixture
def learner():
  CP = CarInterface.get_non_essential_params(CAR.HONDA_CIVIC)

  return ParamsLearner(CP, CP.steerRatio, 1., 0.)


def offset(learner):
  return np.degrees((learner.kf.x[States.ANGLE_OFFSET] + learner.kf.x[States.ANGLE_OFFSET_FAST]).item())


class TestParamsd:
  def test_calibrating(self, learner):
    # The steering reads 2 degrees while the car goes straight
    drive(learner, 10., GearShifter.drive, 20.)

    assert offset(learner) == pytest.approx(2., abs=0.1)

  def test_reverse(self, learner):
    drive(learner, 10., GearShifter.reverse, 3.)

    assert offset(learner) == 0.

  def test_wild_yaw_rate(self, learner):
    drive(learner, 20., GearShifter.drive, 20., yaw_rate=3.)

    # It counts as going straight, give or take 10 degrees a second, so the learner finds the wheel's center slowly
    assert 0.1 < offset(learner) < 1.
