import numpy as np
import pytest

import cereal.messaging as messaging
from cereal import car, log
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.toyota.interface import CarInterface
from openpilot.selfdrive.car.toyota.values import CAR
from openpilot.selfdrive.locationd.torqued import HISTORY, VERSION, TorqueEstimator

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


def learned_factor(candidate, strength):
  estimator = TorqueEstimator(CarInterface.get_non_essential_params(candidate))
  location = {"angularVelocityCalibrated": {"valid": True}, "inputsOK": True, "orientationNED": {"value": [0., 0., 0.]}, "posenetOK": True, "sensorsOK": True}

  steers = np.repeat([-0.35, -0.25, -0.15, -0.05, 0.05, 0.15, 0.25, 0.35], 600)
  for t, steer in enumerate([0.] * estimator.hist_len + list(steers)):
    t *= DT_MDL
    location["angularVelocityCalibrated"]["value"] = [0., 0., float(strength * steer / 25.)]

    estimator.handle_log(t, "carControl", car.CarControl.new_message(latActive=True))
    estimator.handle_log(t, "carOutput", car.CarOutput.new_message(actuatorsOutput={"steer": -float(steer)}))
    estimator.handle_log(t, "carState", car.CarState.new_message(vEgo=25.))
    estimator.handle_log(t, "liveLocationKalman", log.LiveLocationKalman.new_message(**location))

  for _ in range(3000):
    msg = estimator.get_msg()

  return msg.liveTorqueParameters.latAccelFactorFiltered / estimator.offline_latAccelFactor


class TestTorqued:
  def test_another_car_starts_fresh(self):
    params = Params()

    CP = car.CarParams.new_message(carFingerprint="HONDA_CIVIC", carVin="TESTVIN0000000001")
    CP.lateralTuning.init('torque')
    CP.lateralTuning.torque.latAccelFactor = 2.0
    CP.lateralTuning.torque.friction = 0.1
    params.put("CarParamsPrevRoute", CP.to_bytes())

    msg = messaging.new_message('liveTorqueParameters')
    msg.liveTorqueParameters.latAccelFactorFiltered = 2.5
    msg.liveTorqueParameters.frictionCoefficientFiltered = 0.12
    msg.liveTorqueParameters.liveValid = True
    msg.liveTorqueParameters.version = VERSION
    params.put("LiveTorqueParameters", msg.to_bytes())

    for vin, lat_accel_factor in (("TESTVIN0000000001", 2.5), ("TESTVIN0000000002", 2.0)):
      CP.carVin = vin
      assert TorqueEstimator(CP).filtered_params['latAccelFactor'].x == pytest.approx(lat_accel_factor), vin

  @pytest.mark.parametrize("flag", ["calibrated", "inputsOK", "posenetOK", "sensorsOK"])
  def test_bad_reading(self, flag):
    assert len(points_after(**{flag: False})) == 0

  def test_cal_percent(self):
    est = TorqueEstimator(car.CarParams())
    msg = est.get_msg()
    assert msg.liveTorqueParameters.calPerc == 0

    for (low, high), min_pts in zip(est.filtered_points.buckets.keys(),
                                    est.filtered_points.buckets_min_points.values(), strict=True):
      for _ in range(int(min_pts)):
        est.filtered_points.add_point((low + high) / 2.0, 0.0)

    # enough bucket points, but not enough total points
    msg = est.get_msg()
    assert msg.liveTorqueParameters.calPerc == (len(est.filtered_points) / est.min_points_total * 100 + 100) / 2

    # add enough points to bucket with most capacity
    key = list(est.filtered_points.buckets)[0]
    for _ in range(est.min_points_total - len(est.filtered_points)):
      est.filtered_points.add_point((key[0] + key[1]) / 2.0, 0.0)

    msg = est.get_msg()
    assert msg.liveTorqueParameters.calPerc == 100

  def test_learned_delay(self):
    assert points_after(delay=0.6)[0][0] == pytest.approx(0.015 * (END - 0.6), abs=1e-4)

  @pytest.mark.parametrize("candidate, strength, low, high", [
    (CAR.TOYOTA_COROLLA_TSS2, 3.2, 1., 1.),
    (CAR.TOYOTA_RAV4_TSS2, 3., 1.35, 1.54),
    (CAR.TOYOTA_RAV4_TSS2_2022, 5., 1.35, 1.6),
  ])
  def test_learned_factor(self, candidate, strength, low, high):
    assert low <= learned_factor(candidate, strength) <= high

  def test_no_gps(self):
    assert len(points_after()) == 1

  def test_release_drive_starts_fresh(self):
    params = Params()

    params.put_bool("IsReleaseBranch", True)
    msg = TorqueEstimator(CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_TSS2_2022)).get_msg()
    msg.liveTorqueParameters.liveValid = True
    params.put("LiveTorqueParameters", msg.to_bytes())

    # the first start on a test build ended before it saved anything of its own
    params.put_bool("IsReleaseBranch", False)
    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_TSS2_2022)
    params.put("CarParamsPrevRoute", CP.to_bytes())

    assert TorqueEstimator(CP).filtered_params['latAccelFactor'].x == pytest.approx(CP.lateralTuning.torque.latAccelFactor)

  def test_taking_the_wheel(self):
    assert len(points_after(hands_off_until=END - 0.1)) == 0

  def test_turning_off(self):
    assert len(points_after(active_until=END - 0.1)) == 0
