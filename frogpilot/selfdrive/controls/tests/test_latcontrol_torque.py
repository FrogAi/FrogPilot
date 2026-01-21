import math
import pytest

from parameterized import parameterized

from cereal import car, log
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.gm.values import CAR as GM
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.controls.lib.latcontrol_torque import LAT_ACCEL_REQUEST_BUFFER_SECONDS, LatControlTorque
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel

LAT_DELAY = 0.3
V_EGO = 30.


class TorqueDriver:
  def __init__(self, candidate):
    CarInterface, CarController, CarState = interfaces[candidate]
    self.CP = CarInterface.get_non_essential_params(candidate)

    self.CI = CarInterface(self.CP, CarController, CarState)
    self.VM = VehicleModel(self.CP)

    self.controller = LatControlTorque(self.CP, self.CI)

  # Asks for the same turn until the request buffer holds nothing else, then turns on
  def settle(self, requested, measured, roll=0.):
    for _ in range(int(LAT_ACCEL_REQUEST_BUFFER_SECONDS / DT_CTRL)):
      self.step(False, requested, measured=measured, roll=roll)

    torque, _ = self.step(True, requested, measured=measured, roll=roll)

    return -torque

  def step(self, active, requested, measured=0., roll=0.):
    angle = math.degrees(self.VM.get_steer_from_curvature(-measured / V_EGO**2, V_EGO, roll))

    CS = car.CarState.new_message(steeringAngleDeg=angle, vEgo=V_EGO)
    params = log.LiveParametersData.new_message(roll=roll)

    torque, _, lac_log = self.controller.update(active, CS, self.VM, params, False, requested / V_EGO**2, False, LAT_DELAY)

    return torque, lac_log


class TestLatControlTorque:
  def test_error_waits_for_delay(self):
    steering = TorqueDriver(TOYOTA.TOYOTA_RAV4)

    errors = [steering.step(True, 1.)[1].error for _ in range(int(2 * LAT_DELAY / DT_CTRL))]

    assert errors.index(pytest.approx(1.)) == round(LAT_DELAY / DT_CTRL)

  def test_friction(self):
    for error, share in ((0.1, 0.5), (0.4, 1.)):
      steering = TorqueDriver(TOYOTA.TOYOTA_RAV4)
      tune = steering.CP.lateralTuning.torque
      friction = tune.friction

      pushed = steering.settle(error, 0.)
      steering.controller.update_live_torque_params(tune.latAccelFactor, 0., 0.)

      assert pushed - steering.settle(error, 0.) == pytest.approx(share * friction, abs=1e-3), error

  @parameterized.expand([(GM.CHEVROLET_BOLT_EUV,), (TOYOTA.TOYOTA_RAV4,)])
  def test_limits(self, candidate):
    steering = TorqueDriver(candidate)

    for requested in (-10., 10.):
      for _ in range(int(LAT_ACCEL_REQUEST_BUFFER_SECONDS / DT_CTRL)):
        torque, _ = steering.step(True, requested)

      assert torque == pytest.approx(math.copysign(1., -requested), abs=1e-3), requested

  def test_request_buffer(self):
    steering = TorqueDriver(TOYOTA.TOYOTA_COROLLA_TSS2)

    for active, requested in ((True, 1.), (False, 0.)):
      for _ in range(int(LAT_ACCEL_REQUEST_BUFFER_SECONDS / DT_CTRL)):
        steering.step(active, requested)

      assert all(lateral_accel == pytest.approx(requested) for lateral_accel in steering.controller.lat_accel_request_buffer), active

  def test_steady_turn(self):
    steering = TorqueDriver(TOYOTA.TOYOTA_RAV4)
    tune = steering.CP.lateralTuning.torque

    assert steering.settle(0.5, 0.5, roll=0.02) == pytest.approx((0.5 - 9.81 * 0.02) / tune.latAccelFactor, abs=1e-2)

  # A tilted device reads a flat road as banked, and the learned pull takes that away again
  def test_tilted_device(self):
    steering = TorqueDriver(TOYOTA.TOYOTA_RAV4)
    tune = steering.CP.lateralTuning.torque

    steering.controller.update_live_torque_params(tune.latAccelFactor, -9.81 * 0.02, tune.friction)

    assert steering.settle(0., 0., roll=0.02) == pytest.approx(0., abs=1e-3)
