import math
import numpy as np
import pytest

import cereal.messaging as messaging

from parameterized import parameterized

from cereal import car
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.gm.values import CAR as GM
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.car.nissan.values import CAR as NISSAN
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.controls.lib.drive_helpers import clip_curvature

EventName = car.CarEvent.EventName


class SteeringDriver:
  def __init__(self, candidate, **car_params):
    CarInterface, CarController, CarState = interfaces[candidate]
    CP = CarInterface.get_non_essential_params(candidate)
    for name, value in car_params.items():
      setattr(CP, name, value)

    self.controls = Controls(CI=CarInterface(CP, CarController, CarState))

    # controlsd steers by the learned values, which start at the car's own
    self.live_delay = messaging.new_message("liveDelay")
    self.live_delay.liveDelay.lateralDelay = CP.steerActuatorDelay + 0.2

    self.live_parameters = messaging.new_message("liveParameters")
    self.live_parameters.liveParameters.steerRatio = CP.steerRatio
    self.live_parameters.liveParameters.stiffnessFactor = 1.

  def get_angle(self, lateral_accel, v_ego):
    return math.degrees(self.controls.VM.get_steer_from_curvature(-lateral_accel / v_ego**2, v_ego, 0.))

  def step(self, active, lateral_accel, v_ego, angle=0.):
    model = messaging.new_message("modelV2")
    model.modelV2.action.desiredCurvature = lateral_accel / v_ego**2

    self.controls.active = active
    self.controls.events.clear()
    self.controls.sm.update_msgs(0., [self.live_delay.as_reader(), self.live_parameters.as_reader(), model.as_reader()])

    CC, self.lac_log = self.controls.state_control(car.CarState(steeringAngleDeg=angle, vEgo=v_ego).as_reader())

    return CC.actuators.curvature * v_ego**2, EventName.steerSaturated in self.controls.events.names

  # The warning waits until the wheel hasn't been touched for 2 seconds
  def warns(self, *args, **kwargs):
    warnings = [self.step(True, *args, **kwargs)[1] for _ in range(int(4 / DT_CTRL))]

    return any(warnings)


class TestSteering:
  def test_curvature_control(self):
    CS = car.CarState(steeringAngleDeg=10., vEgo=20.).as_reader()

    for steer_control_type in ("curvature", "torque"):
      steering = SteeringDriver(HONDA.HONDA_CIVIC, steerControlType=steer_control_type)
      controls = steering.controls
      controls.active = True
      controls.sm.update_msgs(0., [steering.live_parameters.as_reader()])

      sent = {}
      controls.pm.send = lambda name, message, sent=sent: sent.update({name: message.as_reader()})

      CC, lac_log = controls.state_control(CS)
      controls.publish_logs(CS, 0., CC, lac_log)

      actuators = sent["carControl"].carControl.actuators
      controls_state = sent["controlsState"].controlsState

      assert sent["carControl"].carControl.currentCurvature == controls_state.curvature != 0.

      # The wheel is turned and the driving model asks for straight, so only a curvature car gets a corrected curvature
      assert (actuators.curvature != controls_state.desiredCurvature) == (steer_control_type == "curvature")
      assert (actuators.steer != 0.) == (steer_control_type == "torque")

  def test_curvature_limits(self):
    for v_ego, roll, left, right in ((1., 0., 0.2, 0.2), (30., 0.06, 3.588 / 900, 2.412 / 900)):
      assert clip_curvature(v_ego, 1., 1., roll) == (pytest.approx(left), True), (v_ego, roll)
      assert clip_curvature(v_ego, -1., -1., roll) == (pytest.approx(-right), True), (v_ego, roll)

  def test_curvature_rate(self):
    assert clip_curvature(20., 0., 1., 0.) == (pytest.approx(5. / 400 * DT_CTRL), False)

  def test_learned_delay(self):
    steering = SteeringDriver(TOYOTA.TOYOTA_RAV4)
    steering.live_delay.liveDelay.lateralDelay = 0.5

    steering.step(True, 0., 20.)
    expected = []
    for _ in range(int(1 / DT_CTRL)):
      steering.step(True, 1., 20.)
      expected.append(steering.lac_log.desiredLateralAccel)

    assert np.flatnonzero(expected)[0] == round(0.5 / DT_CTRL)

  @parameterized.expand([(HONDA.HONDA_CIVIC,), (NISSAN.NISSAN_LEAF,), (TOYOTA.TOYOTA_RAV4,)])
  def test_limit_warning(self, candidate):
    # The driving model asks for each of these, and the car turns at no more than the limit
    for requested, actual, warning in ((2., 2., False), (4., 3., True)):
      steering = SteeringDriver(candidate)

      assert steering.warns(requested, 20., angle=steering.get_angle(actual, 20.)) == warning, (requested, actual)

  def test_rolling_back(self):
    for v_ego, steers in ((-4., True), (-2., False)):
      steering = SteeringDriver(GM.CHEVROLET_VOLT)
      for _ in range(int(1 / DT_CTRL)):
        lateral_accel, _ = steering.step(True, 1., v_ego)

      assert (lateral_accel == pytest.approx(1.)) == steers, v_ego

  def test_standstill(self):
    for steers in (True, False):
      steering = SteeringDriver(NISSAN.NISSAN_LEAF)
      steering.controls.CP.steerAtStandstill = steers
      for _ in range(int(1 / DT_CTRL)):
        lateral_accel, _ = steering.step(True, 1e-3, 0.1)

      assert (lateral_accel == pytest.approx(1e-3)) == steers

  def test_start_in_turn(self):
    steering = SteeringDriver(HONDA.HONDA_CIVIC)
    angle = steering.get_angle(2., 20.)

    for _ in range(int(1 / DT_CTRL)):
      steering.step(False, 0., 20., angle=angle)

    lateral_accel, _ = steering.step(True, 0., 20., angle=angle)

    assert lateral_accel == pytest.approx(2. - 5. * DT_CTRL, abs=0.01)
