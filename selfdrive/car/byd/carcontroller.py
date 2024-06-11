from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car.lateral import apply_steer_angle_limits_vm, get_max_angle_delta_vm, get_max_angle_vm
from openpilot.selfdrive.car.interfaces import CarControllerBase
from openpilot.selfdrive.car.byd import bydcan
from openpilot.selfdrive.car.byd.values import CarControllerParams
from openpilot.selfdrive.controls.lib.drive_helpers import rate_limit
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel


def get_safety_CP():
  # match safety, whose steer ratio is quicker than the car's own
  from openpilot.selfdrive.car.byd.interface import CarInterface
  CP = CarInterface.get_non_essential_params("BYD_ATTO_3")
  CP.steerRatio = 14.8
  return CP


class CarController(CarControllerBase):
  def __init__(self, dbc_name, CP, VM):
    self.CP = CP
    self.frame = 0
    self.packer = CANPacker(dbc_name)
    self.apply_angle_last = 0.0
    self.lat_active_last = False

    self.buttons_counter_last = 0
    self.driver_torque_frames = 0
    self.eps_inactive_frames = 0
    self.release_frames = 0

    # Vehicle model used for lateral limiting
    self.VM = VehicleModel(get_safety_CP())

  def update_steering(self, CC, CS):
    # once overpowered, the EPS can stop steering for the rest of the drive, so let go while the driver turns against it
    if abs(CS.out.steeringTorque) > CarControllerParams.STEER_DRIVER_RELEASE:
      self.driver_torque_frames += 1
    else:
      self.driver_torque_frames = 0
    if self.driver_torque_frames >= CarControllerParams.STEER_DRIVER_RELEASE_FRAMES:
      self.release_frames = CarControllerParams.STEER_RELEASE_HOLD_FRAMES
    self.release_frames = max(self.release_frames - 1, 0)

    # safety doesn't apply the wheel speed factor, and takes 0.99 m/s off its lowest recent speed. leave 0.09 m/s of that for rounding
    v_ego_raw = CS.out.vEgoRaw / self.CP.wheelSpeedFactor
    v_ego_safety = max(v_ego_raw - 0.9, 1)
    max_angle_delta = get_max_angle_delta_vm(v_ego_safety, self.VM, CarControllerParams)

    # start with the wheel inside the lateral accel limit. speeding up can shrink the limit faster than safety lets the angle
    # follow, so let go when the next command can't be inside it
    if self.lat_active_last:
      in_limit = abs(self.apply_angle_last) - max_angle_delta <= get_max_angle_vm(v_ego_safety, self.VM, CarControllerParams)
    else:
      max_angle = get_max_angle_vm(max(v_ego_raw, 1), self.VM, CarControllerParams)
      in_limit = abs(CS.out.steeringAngleDeg) < min(max_angle, CarControllerParams.ANGLE_LIMITS.STEER_ANGLE_MAX)
    lat_active = CC.latActive and in_limit and self.release_frames == 0

    # safety resets to its measured angle until controls are allowed, so send one more inactive command to start in sync
    lat_active, self.lat_active_last = lat_active and self.lat_active_last, lat_active

    apply_angle = apply_steer_angle_limits_vm(CC.actuators.steeringAngleDeg, self.apply_angle_last, v_ego_raw,
                                              CS.out.steeringAngleDeg, lat_active, CarControllerParams, self.VM)
    if lat_active:
      apply_angle = rate_limit(apply_angle, self.apply_angle_last, -max_angle_delta, max_angle_delta)
    self.apply_angle_last = apply_angle

    # fault if the EPS doesn't take the angle
    if lat_active and not CS.eps_steering:
      self.eps_inactive_frames += 1
    else:
      self.eps_inactive_frames = 0
    if self.eps_inactive_frames >= CarControllerParams.STEER_FAULT_FRAMES:
      CS.steer_fault_frames = CarControllerParams.STEER_FAULT_HOLD_FRAMES

    return lat_active

  def update(self, CC, CS, now_nanos, frogpilot_toggles):
    can_sends = []
    actuators = CC.actuators
    hud_control = CC.hudControl

    if self.frame % 2:
      lat_active = self.update_steering(CC, CS)
      cntr = (self.frame // 2) % 16
      can_sends.append(bydcan.create_steering_control(self.packer, self.apply_angle_last, lat_active, cntr))
      can_sends.append(bydcan.create_lkas_hud(self.packer, lat_active, cntr, CS.lkas_hud, hud_control))

    # the car ignores a button that's held or out of sequence, so press it right after the car's own messages, for two of every eight
    if CC.cruiseControl.cancel and CS.buttons_counter != self.buttons_counter_last and CS.buttons_counter % 8 < 2:
      can_sends.append(bydcan.create_buttons(self.packer, CS.buttons_counter + 1, cancel=True))
    self.buttons_counter_last = CS.buttons_counter

    new_actuators = actuators.as_builder()
    new_actuators.steeringAngleDeg = float(self.apply_angle_last)

    self.frame += 1
    return new_actuators, can_sends
