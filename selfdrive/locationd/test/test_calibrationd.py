import random

import numpy as np
import pytest

import cereal.messaging as messaging
from cereal import car, log
from openpilot.common.params import Params
from openpilot.selfdrive.car.vin import VIN_UNKNOWN
from openpilot.selfdrive.locationd.calibrationd import Calibrator, INPUTS_NEEDED, INPUTS_WANTED, BLOCK_SIZE, MIN_SPEED_FILTER, \
                                                         MAX_YAW_RATE_FILTER, SMOOTH_CYCLES, HEIGHT_INIT, MAX_ALLOWED_PITCH_SPREAD, MAX_ALLOWED_YAW_SPREAD, \
                                                         YAW_LIMITS, LIMIT_HYSTERESIS, main


def process_messages(c, cam_odo_calib, cycles,
                     cam_odo_speed=MIN_SPEED_FILTER + 1,
                     carstate_speed=MIN_SPEED_FILTER + 1,
                     cam_odo_yr=0.0,
                     cam_odo_speed_std=1e-3,
                     cam_odo_height_std=1e-3):
  old_rpy_weight_prev = 0.0
  for _ in range(cycles):
    assert (old_rpy_weight_prev - c.old_rpy_weight < 1/SMOOTH_CYCLES + 1e-3)
    old_rpy_weight_prev = c.old_rpy_weight
    c.handle_v_ego(carstate_speed)
    c.handle_cam_odom([cam_odo_speed,
                       np.sin(cam_odo_calib[2]) * cam_odo_speed,
                       -np.sin(cam_odo_calib[1]) * cam_odo_speed],
                        [0.0, 0.0, cam_odo_yr],
                        [0.0, 0.0, 0.0],
                        [cam_odo_speed_std, cam_odo_speed_std, cam_odo_speed_std],
                        [0.0, 0.0, HEIGHT_INIT.item()],
                        [cam_odo_height_std, cam_odo_height_std, cam_odo_height_std])

class TestCalibrationd:

  def test_read_saved_params(self):
    msg = messaging.new_message('liveCalibration')
    msg.liveCalibration.validBlocks = random.randint(1, 10)
    msg.liveCalibration.rpyCalib = [random.random() for _ in range(3)]
    msg.liveCalibration.height = [random.random() for _ in range(1)]
    Params().put("CalibrationParams", msg.to_bytes())
    c = Calibrator(param_put=True)

    np.testing.assert_allclose(msg.liveCalibration.rpyCalib, c.rpy)
    np.testing.assert_allclose(msg.liveCalibration.height, c.height)
    assert msg.liveCalibration.validBlocks == c.valid_blocks


  def test_calibration_auto_reset_clears_saved_params(self):
    msg = messaging.new_message('liveCalibration')
    msg.liveCalibration.validBlocks = INPUTS_NEEDED
    msg.liveCalibration.rpyCalib = [0.0, 0.0, 0.0]
    msg.liveCalibration.height = HEIGHT_INIT.tolist()
    Params().put("CalibrationParams", msg.to_bytes())
    c = Calibrator(param_put=True)
    assert c.cal_status == log.LiveCalibrationData.Status.calibrated

    process_messages(c, [0.0, MAX_ALLOWED_PITCH_SPREAD * 1.1, 0.0], BLOCK_SIZE + 10)
    assert c.cal_status == log.LiveCalibrationData.Status.recalibrating
    assert Params().get("CalibrationParams") is None

    reloaded = Calibrator(param_put=True)
    assert reloaded.cal_status == log.LiveCalibrationData.Status.uncalibrated
    assert reloaded.valid_blocks == 0


  def test_calibration_basics(self):
    c = Calibrator(param_put=False)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * (INPUTS_WANTED + 1))
    assert c.valid_blocks == INPUTS_WANTED
    np.testing.assert_allclose(c.rpy, np.zeros(3))
    np.testing.assert_allclose(c.height, HEIGHT_INIT)
    c.reset()


  def test_calibration_low_speed_reject(self):
    c = Calibrator(param_put=False)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * INPUTS_WANTED, cam_odo_speed=MIN_SPEED_FILTER - 1)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * INPUTS_WANTED, carstate_speed=MIN_SPEED_FILTER - 1)
    assert c.valid_blocks == 0
    np.testing.assert_allclose(c.rpy, np.zeros(3))
    np.testing.assert_allclose(c.height, HEIGHT_INIT)


  def test_calibration_yaw_rate_reject(self):
    c = Calibrator(param_put=False)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * INPUTS_WANTED, cam_odo_yr=MAX_YAW_RATE_FILTER)
    assert c.valid_blocks == 0
    np.testing.assert_allclose(c.rpy, np.zeros(3))
    np.testing.assert_allclose(c.height, HEIGHT_INIT)


  def test_calibration_speed_std_reject(self):
    c = Calibrator(param_put=False)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * INPUTS_WANTED, cam_odo_speed_std=1e3)
    assert c.valid_blocks == INPUTS_NEEDED
    np.testing.assert_allclose(c.rpy, np.zeros(3))


  def test_calibration_speed_std_height_reject(self):
    c = Calibrator(param_put=False)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * INPUTS_WANTED, cam_odo_height_std=1e3)
    assert c.valid_blocks == INPUTS_NEEDED
    np.testing.assert_allclose(c.rpy, np.zeros(3))


  def test_calibration_auto_reset(self):
    c = Calibrator(param_put=False)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * (INPUTS_NEEDED + 1))
    assert c.valid_blocks == INPUTS_NEEDED
    np.testing.assert_allclose(c.rpy, [0.0, 0.0, 0.0], atol=1e-3)
    process_messages(c, [0.0, MAX_ALLOWED_PITCH_SPREAD*0.9, MAX_ALLOWED_YAW_SPREAD*0.9], BLOCK_SIZE + 10)
    assert c.valid_blocks == INPUTS_NEEDED + 1
    assert c.cal_status == log.LiveCalibrationData.Status.calibrated

    c = Calibrator(param_put=False)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * (INPUTS_NEEDED + 1))
    assert c.valid_blocks == INPUTS_NEEDED
    np.testing.assert_allclose(c.rpy, [0.0, 0.0, 0.0])
    process_messages(c, [0.0, MAX_ALLOWED_PITCH_SPREAD*1.1, 0.0], BLOCK_SIZE + 10)
    assert c.valid_blocks == 0
    assert c.cal_status == log.LiveCalibrationData.Status.recalibrating
    np.testing.assert_allclose(c.rpy, [0.0, MAX_ALLOWED_PITCH_SPREAD*1.1, 0.0], atol=1e-2)

    c = Calibrator(param_put=False)
    process_messages(c, [0.0, 0.0, 0.0], BLOCK_SIZE * (INPUTS_NEEDED + 1))
    assert c.valid_blocks == INPUTS_NEEDED
    np.testing.assert_allclose(c.rpy, [0.0, 0.0, 0.0])
    process_messages(c, [0.0, 0.0, MAX_ALLOWED_YAW_SPREAD*1.1], BLOCK_SIZE + 10)
    assert c.valid_blocks == 0
    assert c.cal_status == log.LiveCalibrationData.Status.recalibrating
    np.testing.assert_allclose(c.rpy, [0.0, 0.0, MAX_ALLOWED_YAW_SPREAD*1.1], atol=1e-2)


  def test_calibration_limit_hysteresis(self):
    Status = log.LiveCalibrationData.Status
    just_over = float(YAW_LIMITS[1]) + 0.001

    c = Calibrator(param_put=False)
    c.valid_blocks = INPUTS_NEEDED
    for yaw, status in [(just_over, Status.invalid),
                        (YAW_LIMITS[1] - 0.001, Status.calibrated),
                        (just_over, Status.calibrated),
                        (YAW_LIMITS[1] + LIMIT_HYSTERESIS + 0.001, Status.invalid),
                        (just_over, Status.invalid)]:
      c.rpys[:] = [0.0, 0.0, yaw]
      c.update_status()
      assert c.cal_status == status

    # same on the next drive
    for status in (Status.calibrated, Status.invalid):
      msg = messaging.new_message('liveCalibration')
      msg.liveCalibration.validBlocks = INPUTS_WANTED
      msg.liveCalibration.rpyCalib = [0.0, 0.0, just_over]
      msg.liveCalibration.calStatus = status
      Params().put("CalibrationParams", msg.to_bytes())
      assert Calibrator(param_put=True).cal_status == status


  def test_another_car_starts_fresh(self, mocker):
    mocker.patch("openpilot.selfdrive.locationd.calibrationd.Calibrator", side_effect=SystemExit)
    mocker.patch("openpilot.selfdrive.locationd.calibrationd.gc")

    params = Params()
    params.put("CarParamsPrevRoute", car.CarParams.new_message(carFingerprint="HONDA_CIVIC", carVin="TESTVIN0000000001").to_bytes())
    for vin, kept in (("TESTVIN0000000001", True), (VIN_UNKNOWN, True), ("TESTVIN0000000002", False)):
      params.put("CalibrationParams", messaging.new_message('liveCalibration').to_bytes())
      params.put("CarParams", car.CarParams.new_message(carFingerprint="HONDA_CIVIC", carVin=vin).to_bytes())

      with pytest.raises(SystemExit):
        main()

      assert (params.get("CalibrationParams") is not None) == kept, vin


  def test_car_change(self, mocker):
    cases = [
      (("gm", "CHEVROLET_BOLT_EUV"), ("mock", "MOCK"), True),
      (("mock", "MOCK"), ("gm", "CHEVROLET_BOLT_EUV"), True),
      (("gm", "CHEVROLET_BOLT_EUV"), ("toyota", "TOYOTA_RAV4"), False),
    ]

    # Stops main() once it has checked the car
    mocker.patch("openpilot.selfdrive.locationd.calibrationd.Calibrator", side_effect=SystemExit)
    mocker.patch("openpilot.selfdrive.locationd.calibrationd.gc")

    params = Params()
    for (last_name, last_fingerprint), (name, fingerprint), kept in cases:
      params.put("CalibrationParams", messaging.new_message('liveCalibration').to_bytes())
      params.put("CarParams", car.CarParams.new_message(carName=name, carFingerprint=fingerprint).to_bytes())
      params.put("CarParamsPrevRoute", car.CarParams.new_message(carName=last_name, carFingerprint=last_fingerprint).to_bytes())

      with pytest.raises(SystemExit):
        main()

      assert (params.get("CalibrationParams") is not None) == kept, (last_fingerprint, fingerprint)
