import numpy as np
import pytest

from cereal import car, log
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.toyota.interface import CarInterface
from openpilot.selfdrive.car.toyota.values import CAR
from openpilot.selfdrive.locationd.torqued import HISTORY, TorqueEstimator

END = 2 * HISTORY


def points_after(active_until=END, calibrated=True, delay=0.3, hands_off_until=END, **flags):
  estimator = TorqueEstimator(CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_TSS2))
  estimator.handle_log(0., "liveDelay", log.LiveDelayData.new_message(lateralDelay=delay))

  for t in np.arange(0., END + DT_MDL / 2, DT_MDL):
    estimator.handle_log(t, "carControl", car.CarControl.new_message(latActive=bool(t <= active_until)))
    estimator.handle_log(t, "carOutput", car.CarOutput.new_message(actuatorsOutput={"steer": -0.015 * float(t)}))
    estimator.handle_log(t, "carState", car.CarState.new_message(steeringPressed=bool(t > hands_off_until), vEgo=25.))

  location = log.LiveLocationKalman.new_message(**{"inputsOK": True, "posenetOK": True, "sensorsOK": True, **flags})
  location.angularVelocityCalibrated = {"valid": calibrated, "value": [0., 0., 0.02]}
  location.orientationNED = {"valid": False, "value": [0., 0., 0.]}
  estimator.handle_log(END, "liveLocationKalman", location)

  return estimator.filtered_points.get_points()


class TestTorqued:
  def test_learned_delay(self):
    assert points_after(delay=0.6)[0][0] == pytest.approx(0.015 * (END - 0.6), abs=1e-4)

  def test_taking_the_wheel(self):
    assert len(points_after(hands_off_until=END - 0.1)) == 0

  def test_turning_off(self):
    assert len(points_after(active_until=END - 0.1)) == 0
