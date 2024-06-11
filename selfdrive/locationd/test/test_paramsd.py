import json
import numpy as np
import pytest

from cereal import car, log
from openpilot.common.params import Params
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR
from openpilot.selfdrive.car.vin import VIN_UNKNOWN
from openpilot.selfdrive.locationd.helpers import same_vehicle
from openpilot.selfdrive.locationd.models.car_kf import States
from openpilot.selfdrive.locationd.paramsd import ParamsLearner, main

GearShifter = car.CarState.GearShifter

VIN_A, VIN_B = "TESTVIN0000000001", "TESTVIN0000000002"


def drive(learner, seconds, gear, v_ego, yaw_rate=0.):
  location = log.LiveLocationKalman.new_message(posenetOK=True, sensorsOK=True)
  location.angularVelocityCalibrated = {"std": [0.01, 0.01, 0.01], "valid": False, "value": [0., 0., yaw_rate]}
  location.angularVelocityDevice = {"valid": True}
  location.orientationNED = {"std": [0.01, 0.01, 0.01], "value": [0., 0., 0.]}

  for t in np.arange(0., seconds, 0.05):
    learner.handle_log(t, "carState", car.CarState.new_message(gearShifter=gear, steeringAngleDeg=2., vEgo=v_ego))
    learner.handle_log(t, "liveLocationKalman", location)


def make_car_params(vin, fingerprint="HONDA_CIVIC", name="honda", tire_stiffness=1.):
  return car.CarParams.new_message(carFingerprint=fingerprint, carName=name, carVin=vin, steerRatio=15., tireStiffnessFactor=tire_stiffness)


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


class TestSameVehicle:
  def test_same_vehicle(self):
    assert same_vehicle(make_car_params(VIN_A), make_car_params(VIN_A))
    assert not same_vehicle(make_car_params(VIN_A), make_car_params(VIN_B))
    assert not same_vehicle(make_car_params(VIN_A), make_car_params(VIN_A, fingerprint="MOCK"))

  def test_unknown_vin_matches_platform(self):
    # a failed VIN query on either route falls back to matching the platform
    for vins in ((VIN_UNKNOWN, VIN_A), (VIN_A, VIN_UNKNOWN), ("", VIN_A), (VIN_UNKNOWN, VIN_UNKNOWN)):
      assert same_vehicle(make_car_params(vins[0]), make_car_params(vins[1])), vins


class TestParamsdVin:
  @pytest.fixture(autouse=True)
  def saved_params(self, mocker):
    self.learner = mocker.patch("openpilot.selfdrive.locationd.paramsd.ParamsLearner", side_effect=SystemExit)
    mocker.patch("openpilot.selfdrive.locationd.paramsd.config_realtime_process")

    self.save()

  def save(self, **values):
    saved = {"angleOffsetAverageDeg": 2., "carFingerprint": "HONDA_CIVIC", "steerRatio": 16., "stiffnessFactor": 1.}
    Params().put("LiveParameters", json.dumps(saved | values))

  def start(self, last_CP, CP):
    params = Params()
    params.put("CarParams", CP.copy().to_bytes())
    params.put("CarParamsPrevRoute", last_CP.copy().to_bytes())

    with pytest.raises(SystemExit):
      main()

    _, steer_ratio, _, angle_offset, _ = self.learner.call_args.args
    return steer_ratio, pytest.approx(np.degrees(angle_offset))

  def test_vin_change_resets(self):
    assert self.start(make_car_params(VIN_A), make_car_params(VIN_B)) == (15., 0.)

    assert self.start(make_car_params(VIN_B), make_car_params(VIN_B)) == (15., 0.)

  def test_same_vin_restores(self):
    assert self.start(make_car_params(VIN_A), make_car_params(VIN_A)) == (16., 2.)

  def test_tire_stiffness_change_resets(self):
    assert self.start(make_car_params(VIN_A), make_car_params(VIN_A, tire_stiffness=0.444)) == (15., 0.)

  def test_tire_stiffness_is_saved(self, mocker):
    self.learner.side_effect = ParamsLearner
    sm = mocker.patch("openpilot.selfdrive.locationd.paramsd.messaging.SubMaster").return_value
    sm.all_checks.return_value = False
    sm.frame = 0
    sm.update.side_effect = [None, SystemExit]
    sm.updated = {"liveLocationKalman": True}

    CP = CarInterface.get_non_essential_params(CAR.HONDA_CIVIC)
    Params().remove("LiveParameters")
    self.start(CP, CP)

    assert json.loads(Params().get("LiveParameters", block=True))["tireStiffnessFactor"] == CP.tireStiffnessFactor

  def test_tire_stiffness_of_another_start(self):
    # a start that misses a comma pedal, or doesn't recognize the car, has another number than the saved values were learned with
    now = make_car_params(VIN_A, tire_stiffness=0.5)

    self.save(tireStiffnessFactor=0.5)
    assert self.start(make_car_params(VIN_A), now) == (16., 2.)

    self.save(tireStiffnessFactor=1.)
    assert self.start(now, now) == (15., 0.)

  def test_unrecognized_last_drive_restores(self):
    assert self.start(make_car_params(VIN_UNKNOWN, fingerprint="MOCK", name="mock"), make_car_params(VIN_A)) == (16., 2.)

  # OPGM variables
  def test_pedal_name_restores(self):
    # card.py has given the last drive's car this start's name
    pedal_car = make_car_params(VIN_A, fingerprint="HONDA_CIVIC_MODIFIED")

    assert self.start(pedal_car, pedal_car) == (16., 2.)

    self.save(carFingerprint="HONDA_CIVIC_MODIFIED")
    assert self.start(make_car_params(VIN_A), make_car_params(VIN_A)) == (16., 2.)
