import numpy as np
import pytest

import cereal.messaging as messaging

from cereal import log
from openpilot.common.conversions import Conversions as CV
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR
from openpilot.selfdrive.car.interfaces import ACCEL_MAX
from openpilot.selfdrive.controls.lib.drive_helpers import should_stop
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
from openpilot.selfdrive.modeld.constants import ModelConstants

V_EGO = 25.


# Holds the car at one speed, on an open road or while it closes in on a slower lead
def drive(planner, experimental_mode, frames, a_ego=0., angle_offset=0., d_rel=None, force_decel=False, model_accel=0., model_lead_accel=0.,
          model_speed=0., model_stop=False, personality="aggressive", steering_angle=0., v_cruise=120., v_ego=V_EGO, v_lead=0., yaw_rate=0.):
  sm = {service: getattr(messaging.new_message(service), service) for service in ("carState", "controlsState", "liveParameters", "modelV2", "radarState")}
  sm["carState"].aEgo = a_ego
  sm["carState"].steeringAngleDeg = steering_angle
  sm["carState"].vEgo = v_ego
  sm["controlsState"].enabled = True
  sm["controlsState"].experimentalMode = experimental_mode
  sm["controlsState"].forceDecel = force_decel
  sm["controlsState"].longControlState = LongCtrlState.pid
  sm["controlsState"].personality = personality
  sm["controlsState"].vCruise = v_cruise
  sm["liveParameters"].angleOffsetDeg = angle_offset
  sm["modelV2"].action.desiredAcceleration = model_accel
  sm["modelV2"].action.shouldStop = model_stop
  sm["modelV2"].orientationRate.z = [yaw_rate] * ModelConstants.IDX_N
  sm["modelV2"].position = log.XYZTData.new_message(t=ModelConstants.T_IDXS, x=[model_speed * t for t in ModelConstants.T_IDXS])
  sm["modelV2"].velocity.x = [model_speed] * ModelConstants.IDX_N
  for lead in sm["modelV2"].init("leadsV3", 2):
    lead.a = [model_lead_accel] * len(ModelConstants.LEAD_T_IDXS)

  plans = []
  for frame in range(frames):
    if d_rel is not None:
      lead = {"dRel": d_rel - (v_ego - v_lead) * frame * DT_MDL, "modelProb": 1., "status": True, "vLead": v_lead}
      sm["radarState"].leadOne = log.RadarState.LeadData.new_message(**lead)

    planner.update(sm)
    plans.append((planner.output_a_target, planner.fcw))

  return np.array(plans).T


def get_planner(**car_params):
  CP = CarInterface.get_non_essential_params(CAR.HONDA_CIVIC)
  CP.openpilotLongitudinalControl = True

  for param, value in car_params.items():
    setattr(CP, param, value)

  return LongitudinalPlanner(CP, init_v=V_EGO)


class TestLongitudinalPlanner:
  def test_actuator_delay(self):
    late = drive(get_planner(longitudinalActuatorDelay=0.5), False, 20, d_rel=60., v_lead=10.)[0]
    quick = drive(get_planner(longitudinalActuatorDelay=0.15), False, 20, d_rel=60., v_lead=10.)[0]

    # A car that answers later is asked to brake earlier
    assert np.all(late[:5] < quick[:5] - 0.02)

  def test_experimental_mode_boost(self):
    for experimental_mode, boost in ((False, 0.), (True, 0.5)):
      accels = {}
      for personality in ("aggressive", "relaxed"):
        accels[personality] = drive(get_planner(), experimental_mode, 200, model_accel=1., model_speed=V_EGO + 1., personality=personality)[0][-1]

      assert accels["aggressive"] - accels["relaxed"] == pytest.approx(boost, abs=0.01), experimental_mode

  def test_experimental_mode_curve(self):
    for experimental_mode, accel in ((False, 0.8), (True, -0.5)):
      accels = drive(get_planner(), experimental_mode, 60, model_speed=V_EGO, yaw_rate=0.13)[0]

      assert accels[-1] == pytest.approx(accel, abs=0.05), experimental_mode

  def test_experimental_mode_distance(self):
    chill = drive(get_planner(), False, 40, d_rel=60., v_lead=15.)[0]
    experimental = drive(get_planner(), True, 40, d_rel=60., v_lead=15.)[0]

    # The driving model on its own holds the car's speed here
    assert np.all(experimental < chill + 0.05)

  def test_experimental_mode_lead_forecast(self):
    for experimental_mode in (False, True):
      holding = drive(get_planner(), experimental_mode, 20, d_rel=40., v_lead=V_EGO)[0]
      braking = drive(get_planner(), experimental_mode, 20, d_rel=40., model_lead_accel=-3., v_lead=V_EGO)[0]

      assert (braking[-1] < holding[-1] - 0.01) == experimental_mode

  def test_experimental_mode_set_speed(self):
    accels = drive(get_planner(), True, 60, model_accel=ACCEL_MAX, v_cruise=V_EGO * CV.MS_TO_KPH)[0]

    assert np.all(accels < 0.01)

  def test_experimental_mode_stop(self):
    for experimental_mode in (False, True):
      planner = get_planner()

      drive(planner, experimental_mode, 20, model_accel=1., model_stop=True, v_ego=0.2)

      assert planner.output_should_stop == experimental_mode

  def test_experimental_mode_switch_off(self):
    planner = get_planner()

    braking = drive(planner, True, 40, model_accel=-2.)[0]
    switch = drive(planner, False, 60, model_accel=-2.)[0]

    # The set speed raises the gas by 0.8 m/s^3 at this speed
    assert np.all(np.diff([braking[-1], *switch]) < 0.8 * DT_MDL + 0.005)
    assert switch[-1] > 0.

  # The driving model's own smoothing covers 15% of the way each frame
  def test_experimental_mode_switch_on(self):
    planner = get_planner()

    # The slow-down for this curve is over once Chill Mode has been on
    drive(planner, True, 40, model_speed=V_EGO, yaw_rate=0.13)
    speeding_up = drive(planner, False, 60, model_accel=-2.)[0]
    switch = drive(planner, True, 60, model_accel=-2.)[0]

    assert np.all(np.diff([speeding_up[-1], *switch]) > 0.16 * (-2. - speeding_up[-1]))
    assert switch[-1] == pytest.approx(-2., abs=0.01)

  def test_experimental_mode_warning(self):
    chill = np.argmax(drive(get_planner(), False, 100, d_rel=120., v_lead=5.)[1])
    experimental = np.argmax(drive(get_planner(), True, 100, d_rel=120., v_lead=5.)[1])

    assert 0 < experimental <= chill

  # The wheel speed can read 0 while the car is still braking, the speed filter dips below 0 after a stop, and a car can roll backward on a hill
  def test_stays_stopped(self):
    for experimental_mode in (False, True):
      for v_ego in (0.05, -0.05):
        planner = get_planner()

        drive(planner, experimental_mode, 10, d_rel=8., v_ego=2.)
        stopped = drive(planner, experimental_mode, 40, d_rel=6., v_ego=v_ego)[0]

        assert all(should_stop(v_ego, accel) for accel in stopped), (experimental_mode, v_ego)

  # The car's own cruise doesn't follow openpilot's plan, so the warning goes by how the car really slows
  def test_stock_cruise_warning(self):
    warnings = []
    for a_ego in (0., -3.):
      warnings.append(np.argmax(drive(get_planner(openpilotLongitudinalControl=False), False, 100, a_ego=a_ego, d_rel=120., v_lead=5.)[1]))

    assert 0 < warnings[0] < warnings[1]

  def test_turn_limit(self):
    for angle_offset, experimental_mode, accel in ((0., False, 0.), (0., True, 1.5), (8., False, 0.8)):
      accels = drive(get_planner(), experimental_mode, 60, angle_offset=angle_offset, model_accel=1.5, steering_angle=8.)[0]

      assert accels[-1] == pytest.approx(accel, abs=0.05), (angle_offset, experimental_mode)

  def test_unresponsive_driver(self):
    for experimental_mode in (False, True):
      accels = drive(get_planner(), experimental_mode, 60, force_decel=True, model_accel=ACCEL_MAX)[0]

      assert accels[-1] == pytest.approx(-1.2, abs=0.01), experimental_mode

  # The slow-down leaves a harder stop that the driving model asks for as it is
  def test_unresponsive_driver_model_stop(self):
    attentive = drive(get_planner(), True, 40, model_accel=-3.)[0]
    unresponsive = drive(get_planner(), True, 40, force_decel=True, model_accel=-3.)[0]

    assert attentive[-1] == pytest.approx(-3., abs=0.01)
    assert unresponsive == pytest.approx(attentive, abs=0.01)
