import pytest

import cereal.messaging as messaging

from parameterized import parameterized

from cereal import car
from openpilot.common.conversions import Conversions as CV
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.gm.carcontroller import CANCEL_ACCEL
from openpilot.selfdrive.car.gm.values import CAR as GM
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner

from openpilot.opgm.selfdrive.car.tests.test_gm import gm_params
from openpilot.opgm.selfdrive.controls.tests.test_gm_cruise import hyundai_params

CLOSE_LEAD_DISTANCE = 14.
GENTLE_LEAD_DISTANCE = 17.  # m, stock's planner treats a gentle lead closer than this as farther away
LEAD_DISTANCE = 150.

CAR_SPEED = 25.
CLOSE_LEAD_SPEED = 15.
GENTLE_LEAD_SPEED = 20.
STEADY_LEAD_SPEED = 10.

# 1.04 s to start braking (NHTSA 2024-27447) and half of the 3.9 s it takes to lose 15 m/s at 3.86 m/s^2 (Bosetti 2014, Table 5)
WARNING_TIME = 3.  # s


def approach(CP, lead_speed, car_accel=0., enabled=True, engages=False, experimental_mode=False, frames=None, lead_distance=LEAD_DISTANCE,
             model_accel=0.):
  if frames is None:
    frames = int(lead_distance / (CAR_SPEED - lead_speed) / DT_MDL)

  planner = LongitudinalPlanner(CP, init_v=CAR_SPEED)

  model = messaging.new_message("modelV2").modelV2
  model.action.desiredAcceleration = model_accel

  plans = []
  for frame in range(frames):
    if engages and frame == frames - 1:
      enabled = True

    car_state = messaging.new_message("carState").carState
    car_state.aEgo = car_accel
    car_state.vEgo = CAR_SPEED

    controls_state = messaging.new_message("controlsState").controlsState
    controls_state.enabled = enabled
    controls_state.experimentalMode = experimental_mode
    controls_state.vCruise = CAR_SPEED * CV.MS_TO_KPH

    if enabled:
      controls_state.longControlState = LongCtrlState.pid
    else:
      controls_state.longControlState = LongCtrlState.off

    radar_state = messaging.new_message("radarState").radarState
    radar_state.leadOne.dRel = lead_distance - (CAR_SPEED - lead_speed) * frame * DT_MDL
    radar_state.leadOne.modelProb = 1.
    radar_state.leadOne.status = True
    radar_state.leadOne.vLead = lead_speed

    planner.update({
      "carState": car_state,
      "controlsState": controls_state,
      "liveParameters": messaging.new_message("liveParameters").liveParameters,
      "modelV2": model,
      "radarState": radar_state,
    })

    plans.append((planner.fcw, planner.v_desired_trajectory.tolist(), planner.a_desired_trajectory.tolist(), planner.output_a_target))

  return plans


class TestGMControlsFCW:
  def start(self, CP):
    CarInterfaceClass, CarController, CarState = interfaces[CP.carFingerprint]

    self.controls = Controls(CI=CarInterfaceClass(CP, CarController, CarState))
    self.controls.initialized = True

    plan = messaging.new_message("longitudinalPlan")
    plan.longitudinalPlan.fcw = True
    self.controls.sm.update_msgs(0., [plan.as_reader()])

  def step(self, enabled, **driver):
    self.controls.enabled = enabled
    self.controls.update_events(car.CarState(**{"cruiseState": {"available": True}, **driver}).as_reader())

    return car.CarEvent.EventName.fcw in self.controls.events.names

  @parameterized.expand([
    ("brakePressed", True),
    ("buttonEvents", [{"pressed": True, "type": "cancel"}]),
    ("cruiseState", {"available": False}),
    ("gasPressed", True),
    ("regenBraking", True),
  ])
  def test_driver_takes_over(self, field, value):
    for enabled in (True, False):
      self.start(gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True))
      self.step(True)

      assert self.step(False), enabled

      self.step(enabled, **{field: value})

      assert not self.step(False), enabled

  def test_never_enabled(self):
    self.start(gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True))

    assert not self.step(False)

  def test_other_cars(self):
    for CP in (gm_params(GM.CHEVROLET_BOLT_CC), hyundai_params()):
      self.start(CP)

      assert self.step(True), CP.carFingerprint
      assert not self.step(False), CP.carFingerprint


class TestGMPlannerFCW:
  @parameterized.expand([
    (GM.CHEVROLET_BOLT_CC, False, False, -3.5),
    (GM.CHEVROLET_BOLT_CC, False, True, -3.5),
    (GM.CHEVROLET_BOLT_CC, True, False, -0.9),
    (GM.CHEVROLET_EQUINOX_CC, True, False, -0.3),
    (GM.CHEVROLET_VOLT_CC, True, False, -0.3),
  ])
  def test_braking_limit(self, candidate, experimental_long, pedal, hardest):
    plans = approach(gm_params(candidate, experimental_long, pedal=pedal), STEADY_LEAD_SPEED)

    assert min(min(accels) for _, _, accels, _ in plans) == pytest.approx(hardest, abs=0.05)

  def test_braking_limit_experimental(self):
    plans = approach(gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True), CAR_SPEED, experimental_mode=True, frames=20, model_accel=-3.)

    assert plans[-1][3] == pytest.approx(-0.9)

  # openpilot turns on with the plan it made while off
  @parameterized.expand([(False, True), (True, False)])
  def test_engage_slowing(self, pedal, holds_speed):
    plans = approach(gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True, pedal=pedal), CAR_SPEED, car_accel=-1., enabled=False, frames=1)

    assert (plans[0][3] > CANCEL_ACCEL) == holds_speed

  def test_engage_slowing_experimental(self):
    CP = gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True)

    plans = approach(CP, CAR_SPEED, car_accel=-1., enabled=False, engages=True, experimental_mode=True, frames=2)

    assert plans[-1][3] > CANCEL_ACCEL

  # Cruise can't slow the car any more near its lowest set speed, so openpilot turns off there and still warns
  def test_hand_back(self):
    plans = approach(gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True), STEADY_LEAD_SPEED, enabled=False)

    assert any(fcw for fcw, *_ in plans)

  def test_other_cars(self):
    CP = car.CarParams(openpilotLongitudinalControl=True, pcmCruise=True, steerRatio=15., wheelbase=2.7)

    plans = approach(CP, STEADY_LEAD_SPEED)

    CP.carFingerprint = HONDA.HONDA_CIVIC

    assert approach(CP, STEADY_LEAD_SPEED) == plans

  # A car that cuts in closer than regen can slow for
  def test_pedal_close_lead(self):
    plans = approach(gm_params(GM.CHEVROLET_BOLT_CC, pedal=True), CLOSE_LEAD_SPEED, lead_distance=CLOSE_LEAD_DISTANCE)

    assert any(fcw for fcw, *_ in plans)

  def test_pedal_gentle_lead(self):
    frames = int((LEAD_DISTANCE - GENTLE_LEAD_DISTANCE) / (CAR_SPEED - GENTLE_LEAD_SPEED) / DT_MDL)

    plans = approach(gm_params(GM.CHEVROLET_BOLT_CC, pedal=True), GENTLE_LEAD_SPEED, frames=frames)

    assert not any(fcw for fcw, *_ in plans)

  def test_steering_only(self):
    plans = approach(gm_params(GM.CHEVROLET_BOLT_CC), STEADY_LEAD_SPEED)

    assert any(fcw for fcw, *_ in plans)

  def test_warning_time(self):
    plans = approach(gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True), STEADY_LEAD_SPEED)

    assert any(fcw for fcw, *_ in plans[:-int(WARNING_TIME / DT_MDL)])
