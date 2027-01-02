import numpy as np

from opendbc.car.structs import car
from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR
from openpilot.cereal import messaging
from openpilot.common.parameterized import parameterized
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.locationd.torqued import VERSION, TorqueEstimator


def learned_factor(candidate, strength):
  estimator = TorqueEstimator(CarInterface.get_non_essential_params(candidate))
  deviceMotion = messaging.new_message('deviceMotion').deviceMotion
  deviceMotion.inputsOK, deviceMotion.posenetOK, deviceMotion.sensorsOK = True, True, True
  deviceMotion.orientationNED.valid = True

  steers = np.repeat([-0.31, -0.25, -0.15, -0.05, 0.05, 0.15, 0.25, 0.31], 600)
  for t, steer in enumerate([0.] * estimator.hist_len + list(steers)):
    t *= DT_MDL
    deviceMotion.angularVelocityDevice = {'valid': True, 'z': float(strength * steer / 25.)}
    deviceMotion.timestamp = int(t * 1e9)

    estimator.handle_log(t, "carControl", car.CarControl.new_message(latActive=True))
    estimator.handle_log(t, "carOutput", car.CarOutput.new_message(actuatorsOutput={"torque": -float(steer)}))
    estimator.handle_log(t, "carState", car.CarState.new_message(vEgo=25.))
    estimator.handle_log(t, "deviceMotion", deviceMotion)

  for _ in range(3000):  # 75% of the way to what it learned
    msg = estimator.get_msg()

  return msg.lateralTorqueParameters.latAccelFactorFiltered / estimator.offline_latAccelFactor


def save_learned_params(CP, lat_accel_factor):
  Params().put("CarParamsPrevRoute", CP.to_bytes(), block=True)

  msg = messaging.new_message('lateralTorqueParameters')
  msg.lateralTorqueParameters.latAccelFactorFiltered = lat_accel_factor
  msg.lateralTorqueParameters.frictionCoefficientFiltered = 0.12
  msg.lateralTorqueParameters.valid = True
  msg.lateralTorqueParameters.version = VERSION
  Params().put("LiveTorqueParameters", msg.to_bytes(), block=True)


class TestTorqued(OpenpilotTestCase):
  def test_cal_percent(self):
    est = TorqueEstimator(car.CarParams())
    msg = est.get_msg()
    assert msg.lateralTorqueParameters.calPerc == 0

    for (low, high), min_pts in zip(est.filtered_points.buckets.keys(),
                                    est.filtered_points.buckets_min_points.values(), strict=True):
      for _ in range(int(min_pts)):
        est.filtered_points.add_point((low + high) / 2.0, 0.0)

    # enough bucket points, but not enough total points
    msg = est.get_msg()
    assert msg.lateralTorqueParameters.calPerc == (len(est.filtered_points) / est.min_points_total * 100 + 100) / 2

    # add enough points to bucket with most capacity
    key = list(est.filtered_points.buckets)[0]
    for _ in range(est.min_points_total - len(est.filtered_points)):
      est.filtered_points.add_point((key[0] + key[1]) / 2.0, 0.0)

    msg = est.get_msg()
    assert msg.lateralTorqueParameters.calPerc == 100

  def test_another_car_starts_fresh(self):
    CP = car.CarParams.new_message(carFingerprint="HONDA_CIVIC", carVin="TESTVIN0000000001")
    CP.lateralTuning.init('torque')
    CP.lateralTuning.torque.latAccelFactor = 2.0
    CP.lateralTuning.torque.friction = 0.1
    save_learned_params(CP, 2.5)

    for vin, lat_accel_factor in (("TESTVIN0000000001", 2.5), ("TESTVIN0000000002", 2.0)):
      CP.carVin = vin
      self.assertAlmostEqual(TorqueEstimator(CP).filtered_params['latAccelFactor'].x, lat_accel_factor, places=4)

  @parameterized.expand([
    (CAR.TOYOTA_COROLLA_TSS2, 3.2, False, 1.225),
    (CAR.TOYOTA_RAV4_TSS2, 3., False, 1.4),
    (CAR.TOYOTA_RAV4_TSS2, 3., True, 1.225),
    (CAR.TOYOTA_RAV4_TSS2_2022, 5., False, 1.45),
    (CAR.TOYOTA_RAV4_TSS2_2022, 5., True, 1.),
  ])
  def test_learned_factor(self, candidate, strength, is_release, factor):
    Params().put_bool("IsReleaseBranch", is_release, block=True)

    self.assertAlmostEqual(learned_factor(candidate, strength), factor, places=2)

  def test_release_after_test_build(self):
    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_TSS2)
    factor = CP.lateralTuning.torque.latAccelFactor
    save_learned_params(CP, 1.6 * factor)

    for is_release, start in ((False, 1.6), (True, 1.3)):
      Params().put_bool("IsReleaseBranch", is_release, block=True)

      self.assertAlmostEqual(TorqueEstimator(CP).filtered_params['latAccelFactor'].x / factor, start, places=4)
