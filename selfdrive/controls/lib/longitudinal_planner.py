#!/usr/bin/env python3
import math
import numpy as np

import cereal.messaging as messaging
from openpilot.common.conversions import Conversions as CV
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.car.gm.values import CC_ONLY_CAR, CRUISE_ACCEL_MIN, GAS_CRUISE_ACCEL_MIN, GENTLE_CRUISE_CAR
from openpilot.selfdrive.car.interfaces import ACCEL_MIN, ACCEL_MAX
from openpilot.selfdrive.controls.lib.accel_boost import AccelBoost
from openpilot.selfdrive.controls.lib.curve_speed import CurveSpeed
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import LongitudinalMpc, get_jerk_factor, get_T_FOLLOW
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import T_IDXS as T_IDXS_MPC
from openpilot.selfdrive.controls.lib.drive_helpers import V_CRUISE_MAX, V_CRUISE_UNSET, CONTROL_N, MIN_STABLE_DELAY, \
                                                           get_accel_from_plan, should_stop, smooth_value
from openpilot.common.swaglog import cloudlog

from openpilot.frogpilot.selfdrive.controls.lib.frogpilot_longitudinal_planner import FrogPilotLongitudinalPlanner

A_CRUISE_MAX_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MAX_BP = [0., 10.0, 25., 40.]
J_CRUISE_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MIN = -0.5
A_FORCE_DECEL_MIN = -1.2  # unresponsive driver, soft disable
LONG_SMOOTH_SECONDS = 0.3  # modeld.py
CONTROL_N_T_IDX = ModelConstants.T_IDXS[:CONTROL_N]

# Lookup table for turns
_A_TOTAL_MAX_V = [1.7, 3.2]
_A_TOTAL_MAX_BP = [20., 40.]

def get_max_accel(v_ego):
  return np.interp(v_ego, A_CRUISE_MAX_BP, A_CRUISE_MAX_VALS)

def get_cruise_accel(e2e, v_cruise, v_ego, a_cruise_prev, a_target_prev, angle_steers, CP, dt, a_min=A_CRUISE_MIN, max_accel=ACCEL_MAX):
  if not e2e:
    a_total_max = np.interp(v_ego, _A_TOTAL_MAX_BP, _A_TOTAL_MAX_V)
    a_y = v_ego ** 2 * angle_steers * CV.DEG_TO_RAD / (CP.steerRatio * CP.wheelbase)
    a_x_allowed = math.sqrt(max(a_total_max ** 2 - a_y ** 2, 0.))
    max_accel = min(max_accel, a_x_allowed)

  target_accel = np.clip(v_cruise - v_ego, a_min, max_accel)
  j_cruise = np.interp(v_ego, A_CRUISE_MAX_BP, J_CRUISE_VALS)
  target_accel = float(np.clip(target_accel, min(a_cruise_prev, a_target_prev) - j_cruise * dt, a_cruise_prev + j_cruise * dt))

  return target_accel


class LongitudinalPlanner:
  def __init__(self, CP, init_v=0.0, init_a=0.0, dt=DT_MDL):
    self.CP = CP
    self.mpc = LongitudinalMpc(dt=dt)
    self.fcw = False
    self.dt = dt
    self.accel_boost = AccelBoost()
    self.curve_speed = CurveSpeed(dt)
    self.action_t = CP.longitudinalActuatorDelay + DT_MDL

    self.v_desired_filter = FirstOrderFilter(init_v, 2.0, self.dt)
    self.a_cruise = init_a
    self.e2e_offset = 0.0
    self.output_a_target = init_a
    self.output_should_stop = False

    self.v_desired_trajectory = np.zeros(CONTROL_N)
    self.a_desired_trajectory = np.zeros(CONTROL_N)
    self.j_desired_trajectory = np.zeros(CONTROL_N)

    # OPGM variables
    self.plain_cruise = CP.carFingerprint in CC_ONLY_CAR and CP.pcmCruise

    # Stock treats a close lead as farther away, which hides a crash that openpilot can't brake hard enough to avoid on these cars
    self.mpc.clip_lead_distance = CP.carFingerprint not in CC_ONLY_CAR

    if CP.openpilotLongitudinalControl and self.plain_cruise:
      if CP.carFingerprint in GENTLE_CRUISE_CAR:
        self.mpc.accel_min = GAS_CRUISE_ACCEL_MIN
      else:
        self.mpc.accel_min = CRUISE_ACCEL_MIN

    # FrogPilot variables
    self.frogpilot_longitudinal_planner = FrogPilotLongitudinalPlanner()

  def update(self, sm, frogpilot_toggles=None):
    v_ego = max(sm['carState'].vEgo, 0.)
    v_cruise_kph = min(sm['controlsState'].vCruise, V_CRUISE_MAX)
    v_cruise = v_cruise_kph * CV.KPH_TO_MS
    a_cruise_min = A_CRUISE_MIN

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
      self.accel_boost.reset()
      self.curve_speed.reset()

      # OPGM variables
      if self.plain_cruise:
        # Cruise holds the car's speed once it's on. Asking a slowing car to keep slowing would turn cruise off again near its lowest set speed
        self.a_cruise = max(self.a_cruise, 0.)
        self.output_a_target = self.a_cruise

    # Chill Mode takes over from the driving model's acceleration
    if self.mpc.source == 'e2e' and not sm['controlsState'].experimentalMode:
      self.a_cruise = self.output_a_target

    # Prevent divergence, smooth in current v_ego
    self.v_desired_filter.x = max(0.0, self.v_desired_filter.update(v_ego))

    max_accel = ACCEL_MAX if sm['controlsState'].experimentalMode else get_max_accel(self.v_desired_filter.x)

    # FrogPilot variables
    self.frogpilot_longitudinal_planner.update(get_jerk_factor(sm["controlsState"].personality), max_accel, a_cruise_min, sm,
                                               get_T_FOLLOW(sm["controlsState"].personality), v_cruise, frogpilot_toggles)

    a_cruise_min = self.frogpilot_longitudinal_planner.min_acceleration
    v_cruise = self.frogpilot_longitudinal_planner.v_cruise

    if sm['controlsState'].forceDecel:
      v_cruise = 0.0
      a_cruise_min = A_FORCE_DECEL_MIN

    # No change cost when user is controlling the speed, or when standstill
    prev_accel_constraint = not (reset_state or sm['carState'].standstill)

    # Gas and brake follow the plan's acceleration and not its speed, so the plan starts from the speed the car really has
    if self.CP.openpilotLongitudinalControl:
      a_start = self.output_a_target
    else:
      a_start = sm['carState'].aEgo

    # A plan can't go below a stop, so one that starts from more braking than the car has speed left for asks for gas right after
    a_start = max(a_start, -2 * v_ego / max(self.action_t, MIN_STABLE_DELAY))

    if self.CP.openpilotLongitudinalControl and sm['controlsState'].experimentalMode and len(sm['modelV2'].leadsV3):
      modelV2 = sm['modelV2']
    else:
      modelV2 = None

    self.mpc.set_weights(prev_accel_constraint, self.frogpilot_longitudinal_planner.jerk_factor)
    self.mpc.set_cur_state(v_ego, a_start)
    x, v, a, j = np.zeros((4, len(T_IDXS_MPC)))  # not used in ACC mode
    self.mpc.update(modelV2, sm['radarState'], v_cruise, x, v, a, j, self.frogpilot_longitudinal_planner.t_follow)

    self.v_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.v_solution)
    self.a_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.a_solution)
    self.j_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC[:-1], self.mpc.j_solution)

    # TODO counter is only needed because radar is glitchy, remove once radar is gone
    self.fcw = self.mpc.crash_cnt > 2 and not sm['carState'].standstill
    if self.fcw:
      cloudlog.info("FCW triggered")

    # Save starting point for next iteration
    a_prev = self.output_a_target

    output_a_target_mpc = get_accel_from_plan(self.v_desired_trajectory, self.a_desired_trajectory, CONTROL_N_T_IDX,
                                              action_t=self.action_t)
    output_should_stop_mpc = should_stop(v_ego, output_a_target_mpc)
    output_should_stop_e2e = sm['modelV2'].action.shouldStop

    steer_angle_without_offset = sm['carState'].steeringAngleDeg - sm['liveParameters'].angleOffsetDeg
    self.a_cruise = get_cruise_accel(sm['controlsState'].experimentalMode, v_cruise, self.v_desired_filter.x,
                                     self.a_cruise, self.output_a_target, steer_angle_without_offset, self.CP, self.dt,
                                     a_cruise_min, self.frogpilot_longitudinal_planner.max_acceleration)
    cruise_should_stop = should_stop(v_ego, self.a_cruise)

    candidates = [(output_a_target_mpc, self.mpc.source, output_should_stop_mpc),
                  (self.a_cruise, 'cruise', cruise_should_stop)]
    if sm['controlsState'].experimentalMode:
      curve_offset = self.curve_speed.update(sm['modelV2'], sm['liveParameters'].roll)
      output_a_target_e2e = sm['modelV2'].action.desiredAcceleration + curve_offset
      output_a_target_e2e = self.accel_boost.update(sm, output_a_target_e2e, curve_offset)
      self.e2e_offset = smooth_value(0., self.e2e_offset, LONG_SMOOTH_SECONDS)
      candidates.append((output_a_target_e2e + self.e2e_offset, 'e2e', output_should_stop_e2e))

    output_a_target, self.mpc.source, _ = min(candidates, key=lambda c: c[0])
    self.output_should_stop = any(should_stop for _, _, should_stop in candidates)
    self.output_a_target = np.clip(output_a_target, self.mpc.accel_min, ACCEL_MAX)

    # Experimental Mode takes over from Chill Mode's acceleration
    if not sm['controlsState'].experimentalMode:
      self.accel_boost.reset()
      self.curve_speed.reset()
      self.e2e_offset = self.output_a_target - sm['modelV2'].action.desiredAcceleration

    self.v_desired_filter.x = self.v_desired_filter.x + self.dt * (self.output_a_target + a_prev) / 2.0

  def publish(self, sm, pm):
    plan_send = messaging.new_message('longitudinalPlan')

    plan_send.valid = sm.all_checks(service_list=['carState', 'controlsState'])


    longitudinalPlan = plan_send.longitudinalPlan
    longitudinalPlan.modelMonoTime = sm.logMonoTime['modelV2']
    longitudinalPlan.processingDelay = (plan_send.logMonoTime / 1e9) - sm.logMonoTime['modelV2']
    longitudinalPlan.solverExecutionTime = self.mpc.solve_time

    longitudinalPlan.allowBrake = True
    longitudinalPlan.allowThrottle = True

    longitudinalPlan.speeds = self.v_desired_trajectory.tolist()
    longitudinalPlan.accels = self.a_desired_trajectory.tolist()
    longitudinalPlan.jerks = self.j_desired_trajectory.tolist()

    longitudinalPlan.hasLead = sm['radarState'].leadOne.status or sm['radarState'].leadTwo.status
    longitudinalPlan.longitudinalPlanSource = self.mpc.source
    longitudinalPlan.fcw = self.fcw

    longitudinalPlan.aTarget = float(self.output_a_target)
    longitudinalPlan.shouldStop = bool(self.output_should_stop)
    longitudinalPlan.allowBrake = True
    longitudinalPlan.allowThrottle = True

    pm.send('longitudinalPlan', plan_send)
