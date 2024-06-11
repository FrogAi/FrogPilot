import numpy as np
from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car import apply_driver_steer_torque_limits
from openpilot.selfdrive.car.interfaces import CarControllerBase
from openpilot.selfdrive.car.rivian.riviancan import create_lka_steering, create_longitudinal, create_wheel_touch, create_adas_status
from openpilot.selfdrive.car.rivian.values import CarControllerParams, RivianFlags


class CarController(CarControllerBase):
  def __init__(self, dbc_name, CP, VM):
    self.CP = CP
    self.apply_steer_last = 0
    self.packer = CANPacker(dbc_name)
    self.frame = 0

    self.cancel_frames = 0

  def update(self, CC, CS, now_nanos, frogpilot_toggles):
    actuators = CC.actuators
    can_sends = []

    # Rivian EPS stops steering on heavy driver override, and only starts again once the driver eases off and we've released the request
    lat_active = CC.latActive and CS.hands_on_level < 2

    apply_steer = 0
    steer_max = round(float(np.interp(CS.out.vEgoRaw, CarControllerParams.STEER_MAX_LOOKUP[0],
                                      CarControllerParams.STEER_MAX_LOOKUP[1])))
    if lat_active:
      new_steer = int(round(CC.actuators.steer * steer_max))
      apply_steer = apply_driver_steer_torque_limits(new_steer, self.apply_steer_last,
                                                     CS.out.steeringTorque, CarControllerParams, steer_max)

    # send steering command
    self.apply_steer_last = apply_steer
    can_sends.append(create_lka_steering(self.packer, self.frame, CS.acm_lka_hba_cmd, apply_steer, CC.enabled, lat_active))

    if self.frame % 5 == 0 and not (self.CP.flags & RivianFlags.GEN2):
      can_sends.append(create_wheel_touch(self.packer, CS.sccm_wheel_touch, CC.enabled))

    # Longitudinal control
    if self.CP.openpilotLongitudinalControl:
      accel = float(np.clip(actuators.accel, CarControllerParams.ACCEL_MIN, CarControllerParams.ACCEL_MAX))
      can_sends.append(create_longitudinal(self.packer, self.frame, accel, CC.enabled))

    interface_status = None
    if CC.cruiseControl.cancel:
      # if there is a noEntry, we need to send a status of "available" before the ACM will accept "unavailable"
      # send "available" right away as the VDM itself takes a few frames to acknowledge
      interface_status = 1 if self.cancel_frames < 5 else 0
      self.cancel_frames += 1
    else:
      self.cancel_frames = 0

    for msg in CS.vdm_adas_status:
      can_sends.append(create_adas_status(self.packer, msg, interface_status))

    new_actuators = actuators.as_builder()
    new_actuators.steer = apply_steer / steer_max
    new_actuators.steerOutputCan = apply_steer

    self.frame += 1
    return new_actuators, can_sends
