import numpy as np

from cereal import car, log
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.toyota.interface import CarInterface
from openpilot.selfdrive.car.toyota.values import CAR
from openpilot.selfdrive.locationd.torqued import HISTORY, TorqueEstimator

END = 2 * HISTORY


def points_after(active_until=END, calibrated=True, hands_off_until=END, **flags):
  estimator = TorqueEstimator(CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_TSS2))

  for t in np.arange(0., END + DT_MDL / 2, DT_MDL):
    estimator.handle_log(t, "carControl", car.CarControl.new_message(latActive=bool(t <= active_until)))
    estimator.handle_log(t, "carOutput", car.CarOutput.new_message(actuatorsOutput={"steer": -0.15}))
    estimator.handle_log(t, "carState", car.CarState.new_message(steeringPressed=bool(t > hands_off_until), vEgo=25.))

  location = log.LiveLocationKalman.new_message(**{"inputsOK": True, "posenetOK": True, "sensorsOK": True, **flags})
  location.angularVelocityCalibrated = {"valid": calibrated, "value": [0., 0., 0.02]}
  location.orientationNED = {"valid": False, "value": [0., 0., 0.]}
  estimator.handle_log(END, "liveLocationKalman", location)

  return len(estimator.filtered_points)


class TestTorqued:
  def test_taking_the_wheel(self):
    assert points_after(hands_off_until=END - 0.1) == 0

  def test_turning_off(self):
    assert points_after(active_until=END - 0.1) == 0
