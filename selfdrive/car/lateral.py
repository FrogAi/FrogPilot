import math
import numpy as np
from dataclasses import dataclass
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car import ACCELERATION_DUE_TO_GRAVITY
from openpilot.selfdrive.controls.lib.drive_helpers import rate_limit
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel

# - ISO 11270
ISO_LATERAL_ACCEL = 3.0  # m/s^2

# - Common angle/curvature safety limits
# Add extra tolerance for average banked road since safety doesn't have the roll
AVERAGE_ROAD_ROLL = 0.06  # ~3.4 degrees, 6% superelevation. higher actual roll lowers lateral acceleration
MAX_LATERAL_ACCEL = ISO_LATERAL_ACCEL + (ACCELERATION_DUE_TO_GRAVITY * AVERAGE_ROAD_ROLL)  # ~3.6 m/s^2
# Lower than ISO 11270 lateral jerk limit (5.0 m/s^3) with bank tolerance, matches safety MAX_LATERAL_JERK
MAX_LATERAL_JERK = 3.0 + (ACCELERATION_DUE_TO_GRAVITY * AVERAGE_ROAD_ROLL)  # ~3.6 m/s^3


@dataclass
class AngleSteeringLimitsVM:
  # uses apply_steer_angle_limits_vm
  # Max accepted by the EPS
  STEER_ANGLE_MAX: float
  MAX_LATERAL_ACCEL: float = MAX_LATERAL_ACCEL
  MAX_LATERAL_JERK: float = MAX_LATERAL_JERK
  # Used for comfort or to prevent faults at low speed
  MAX_ANGLE_RATE: float = math.inf


@dataclass
class CurvatureSteeringLimits:
  # Max accepted by the EPS
  CURVATURE_MAX: float
  MAX_LATERAL_ACCEL: float = MAX_LATERAL_ACCEL
  MAX_LATERAL_JERK: float = MAX_LATERAL_JERK

  def apply_limits(self, apply_curvature: float, apply_curvature_last: float, v_ego: float, curvature: float,
                   lat_active: bool, steer_step: int) -> float:
    """Apply accel and jerk constraints to curvature."""
    v_ego = max(v_ego, 1)

    # *** max lateral accel limit ***
    max_curvature = self.MAX_LATERAL_ACCEL / (v_ego ** 2)
    new_apply_curvature = float(np.clip(apply_curvature, -max_curvature, max_curvature))

    # *** max lateral jerk limit ***
    max_jerk = (self.MAX_LATERAL_JERK / (v_ego ** 2)) * (steer_step * DT_CTRL)
    new_apply_curvature = float(np.clip(new_apply_curvature, apply_curvature_last - max_jerk, apply_curvature_last + max_jerk))

    # curvature is current curvature when inactive
    if not lat_active:
      new_apply_curvature = curvature

    # prevent fault
    return float(np.clip(new_apply_curvature, -self.CURVATURE_MAX, self.CURVATURE_MAX))


def get_max_angle_delta_vm(v_ego_raw: float, VM: VehicleModel, limits):
  """Calculate the maximum steering angle rate based on lateral jerk limits."""
  max_curvature_rate_sec = limits.ANGLE_LIMITS.MAX_LATERAL_JERK / (v_ego_raw ** 2)  # (1/m)/s
  max_angle_rate_sec = math.degrees(VM.get_steer_from_curvature(max_curvature_rate_sec, v_ego_raw, 0))  # deg/s
  return max_angle_rate_sec * (DT_CTRL * limits.STEER_STEP)


def get_max_angle_vm(v_ego_raw: float, VM: VehicleModel, limits):
  """Calculate the maximum steering angle based on lateral acceleration limits."""
  max_curvature = limits.ANGLE_LIMITS.MAX_LATERAL_ACCEL / (v_ego_raw ** 2)  # 1/m
  return math.degrees(VM.get_steer_from_curvature(max_curvature, v_ego_raw, 0))  # deg


def apply_steer_angle_limits_vm(apply_angle: float, apply_angle_last: float, v_ego_raw: float, steering_angle: float,
                                lat_active: bool, limits, VM: VehicleModel) -> float:
  """Apply jerk, accel, and safety limit constraints to steering angle."""
  v_ego_raw = max(v_ego_raw, 1)

  # *** max lateral jerk limit ***
  max_angle_delta = get_max_angle_delta_vm(v_ego_raw, VM, limits)

  # prevent fault/low speed comfort
  max_angle_delta = min(max_angle_delta, limits.ANGLE_LIMITS.MAX_ANGLE_RATE)
  new_apply_angle = rate_limit(apply_angle, apply_angle_last, -max_angle_delta, max_angle_delta)

  # *** max lateral accel limit ***
  max_angle = get_max_angle_vm(v_ego_raw, VM, limits)
  new_apply_angle = np.clip(new_apply_angle, -max_angle, max_angle)

  # angle is current angle when inactive
  if not lat_active:
    new_apply_angle = steering_angle

  # prevent fault
  return float(np.clip(new_apply_angle, -limits.ANGLE_LIMITS.STEER_ANGLE_MAX, limits.ANGLE_LIMITS.STEER_ANGLE_MAX))
