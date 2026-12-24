#!/usr/bin/env python3
import math
import numpy as np

import cereal.messaging as messaging
from openpilot.common.conversions import Conversions as CV
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.car.interfaces import ACCEL_MIN, ACCEL_MAX
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import LongitudinalMpc
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import T_IDXS as T_IDXS_MPC
from openpilot.selfdrive.controls.lib.drive_helpers import V_CRUISE_MAX, V_CRUISE_UNSET, CONTROL_N, MIN_STABLE_DELAY, \
                                                           get_speed_error, get_accel_from_plan, should_stop
from openpilot.common.swaglog import cloudlog

A_CRUISE_MAX_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MAX_BP = [0., 10.0, 25., 40.]
J_CRUISE_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MIN = -0.5
A_FORCE_DECEL_MIN = -1.2  # unresponsive driver, soft disable
CONTROL_N_T_IDX = ModelConstants.T_IDXS[:CONTROL_N]

# Lookup table for turns
_A_TOTAL_MAX_V = [1.7, 3.2]
_A_TOTAL_MAX_BP = [20., 40.]

def get_max_accel(v_ego):
  return np.interp(v_ego, A_CRUISE_MAX_BP, A_CRUISE_MAX_VALS)

def get_cruise_accel(v_cruise, v_ego, a_cruise_prev, a_target_prev, angle_steers, CP, dt, a_min=A_CRUISE_MIN):
  a_total_max = np.interp(v_ego, _A_TOTAL_MAX_BP, _A_TOTAL_MAX_V)
  a_y = v_ego ** 2 * angle_steers * CV.DEG_TO_RAD / (CP.steerRatio * CP.wheelbase)
  a_x_allowed = math.sqrt(max(a_total_max ** 2 - a_y ** 2, 0.))
  max_accel = min(get_max_accel(v_ego), a_x_allowed)

  target_accel = np.clip(v_cruise - v_ego, a_min, max_accel)
  j_cruise = np.interp(v_ego, A_CRUISE_MAX_BP, J_CRUISE_VALS)
  target_accel = float(np.clip(target_accel, min(a_cruise_prev, a_target_prev) - j_cruise * dt, a_cruise_prev + j_cruise * dt))

  return target_accel


class LongitudinalPlanner:
  def __init__(self, CP, init_v=0.0, init_a=0.0, dt=DT_MDL):
    self.CP = CP
    self.mpc = LongitudinalMpc(dt=dt)
    self.e2e_mpc = LongitudinalMpc(mode='blended', dt=dt)
    self.fcw = False
    self.source = self.mpc.source
    self.dt = dt
    self.action_t = CP.longitudinalActuatorDelay + DT_MDL

    self.v_desired_filter = FirstOrderFilter(init_v, 2.0, self.dt)
    self.a_cruise = init_a
    self.v_model_error = 0.0
    self.output_a_target = init_a
    self.output_should_stop = False

    self.v_desired_trajectory = np.zeros(CONTROL_N)
    self.a_desired_trajectory = np.zeros(CONTROL_N)
    self.j_desired_trajectory = np.zeros(CONTROL_N)
    self.solverExecutionTime = 0.0

  @staticmethod
  def parse_model(model_msg, model_error):
    if (len(model_msg.position.x) == ModelConstants.IDX_N and
       len(model_msg.velocity.x) == ModelConstants.IDX_N and
       len(model_msg.acceleration.x) == ModelConstants.IDX_N):
      x = np.interp(T_IDXS_MPC, ModelConstants.T_IDXS, model_msg.position.x) - model_error * T_IDXS_MPC
      v = np.interp(T_IDXS_MPC, ModelConstants.T_IDXS, model_msg.velocity.x) - model_error
      a = np.interp(T_IDXS_MPC, ModelConstants.T_IDXS, model_msg.acceleration.x)
      j = np.zeros(len(T_IDXS_MPC))
    else:
      x = np.zeros(len(T_IDXS_MPC))
      v = np.zeros(len(T_IDXS_MPC))
      a = np.zeros(len(T_IDXS_MPC))
      j = np.zeros(len(T_IDXS_MPC))
    return x, v, a, j

  def get_mpc_accel(self, mpc):
    speeds = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, mpc.v_solution)
    accels = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, mpc.a_solution)
    return get_accel_from_plan(speeds, accels, CONTROL_N_T_IDX, action_t=self.action_t)

  def update(self, sm):
    experimental_mode = sm['controlsState'].experimentalMode

    v_ego = max(sm['carState'].vEgo, 0.)
    v_cruise_kph = min(sm['controlsState'].vCruise, V_CRUISE_MAX)
    v_cruise = v_cruise_kph * CV.KPH_TO_MS
    a_cruise_min = A_CRUISE_MIN
    if sm['controlsState'].forceDecel:
      v_cruise = 0.0
      a_cruise_min = A_FORCE_DECEL_MIN

    long_control_off = sm['controlsState'].longControlState == LongCtrlState.off

    # Reset current state when not engaged, or user is controlling the speed
    reset_state = long_control_off if self.CP.openpilotLongitudinalControl else not sm['controlsState'].enabled
    # PCM cruise speed may be updated a few cycles later, check if initialized
    v_cruise_initialized = sm['controlsState'].vCruise != V_CRUISE_UNSET
    reset_state = reset_state or not v_cruise_initialized

    if reset_state:
      self.v_desired_filter.x = v_ego
      self.output_a_target = np.clip(sm['carState'].aEgo, ACCEL_MIN, ACCEL_MAX)
      self.a_cruise = self.output_a_target

    # Prevent divergence, smooth in current v_ego
    self.v_desired_filter.x = max(0.0, self.v_desired_filter.update(v_ego))
    # Compute model v_ego error
    self.v_model_error = get_speed_error(sm['modelV2'], v_ego)

    # No change cost when user is controlling the speed, or when standstill
    prev_accel_constraint = not (reset_state or sm['carState'].standstill)

    # Gas and brake follow the plan's acceleration and not its speed, so the plan starts from the speed the car really has
    if self.CP.openpilotLongitudinalControl:
      a_start = self.output_a_target
    else:
      a_start = sm['carState'].aEgo

    # A plan can't go below a stop, so one that starts from more braking than the car has speed left for asks for gas right after
    a_start = max(a_start, -2 * v_ego / max(self.action_t, MIN_STABLE_DELAY))

    # Experimental Mode follows the driving model's plan, and never gets closer to the car ahead than Chill Mode's plan would
    if experimental_mode:
      mpcs = [self.mpc, self.e2e_mpc]
    else:
      mpcs = [self.mpc]

    for mpc in mpcs:
      x, v, a, j = self.parse_model(sm['modelV2'], self.v_model_error)
      mpc.set_weights(prev_accel_constraint, personality=sm['controlsState'].personality)
      mpc.set_cur_state(v_ego, a_start)
      mpc.update(sm['radarState'], v_cruise, x, v, a, j, personality=sm['controlsState'].personality)

    mpc = min(mpcs, key=self.get_mpc_accel)
    output_a_target = self.get_mpc_accel(mpc)
    self.source = mpc.source
    self.solverExecutionTime = sum(mpc.solve_time for mpc in mpcs)

    self.a_desired_trajectory_full = np.interp(ModelConstants.T_IDXS, T_IDXS_MPC, mpc.a_solution)
    self.v_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, mpc.v_solution)
    self.a_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, mpc.a_solution)
    self.j_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC[:-1], mpc.j_solution)

    # TODO counter is only needed because radar is glitchy, remove once radar is gone
    self.fcw = any(mpc.crash_cnt > 2 for mpc in mpcs) and not sm['carState'].standstill
    if self.fcw:
      cloudlog.info("FCW triggered")

    # Save starting point for next iteration
    a_prev = self.output_a_target

    if not experimental_mode or sm['controlsState'].forceDecel:
      steer_angle_without_offset = sm['carState'].steeringAngleDeg - sm['liveParameters'].angleOffsetDeg
      self.a_cruise = get_cruise_accel(v_cruise, self.v_desired_filter.x, self.a_cruise, self.output_a_target,
                                       steer_angle_without_offset, self.CP, self.dt, a_cruise_min)

      if self.a_cruise < output_a_target:
        output_a_target = self.a_cruise
        self.source = 'cruise'

      # Experimental Mode takes over from Chill Mode's acceleration
      if not experimental_mode:
        self.e2e_mpc.prev_a[:] = output_a_target
    else:
      # The driving model's plan holds the set speed itself, so Chill Mode takes over from its acceleration
      self.a_cruise = output_a_target

    self.output_should_stop = should_stop(v_ego, output_a_target)
    self.output_a_target = np.clip(output_a_target, ACCEL_MIN, ACCEL_MAX)
    self.v_desired_filter.x = self.v_desired_filter.x + self.dt * (self.output_a_target + a_prev) / 2.0

  def publish(self, sm, pm):
    plan_send = messaging.new_message('longitudinalPlan')

    plan_send.valid = sm.all_checks(service_list=['carState', 'controlsState'])


    longitudinalPlan = plan_send.longitudinalPlan
    longitudinalPlan.modelMonoTime = sm.logMonoTime['modelV2']
    longitudinalPlan.processingDelay = (plan_send.logMonoTime / 1e9) - sm.logMonoTime['modelV2']
    longitudinalPlan.solverExecutionTime = self.solverExecutionTime

    longitudinalPlan.allowBrake = True
    longitudinalPlan.allowThrottle = True

    longitudinalPlan.speeds = self.v_desired_trajectory.tolist()
    longitudinalPlan.accels = self.a_desired_trajectory.tolist()
    longitudinalPlan.jerks = self.j_desired_trajectory.tolist()

    longitudinalPlan.hasLead = sm['radarState'].leadOne.status or sm['radarState'].leadTwo.status
    longitudinalPlan.longitudinalPlanSource = self.source
    longitudinalPlan.fcw = self.fcw

    longitudinalPlan.aTarget = float(self.output_a_target)
    longitudinalPlan.shouldStop = bool(self.output_should_stop)
    longitudinalPlan.allowBrake = True
    longitudinalPlan.allowThrottle = True

    pm.send('longitudinalPlan', plan_send)
