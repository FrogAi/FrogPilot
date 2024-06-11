import numpy as np
from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car.lateral import apply_steer_angle_limits_vm, get_max_angle_vm
from openpilot.selfdrive.car.interfaces import CarControllerBase
from openpilot.selfdrive.car.tesla.teslacan import TeslaCAN
from openpilot.selfdrive.car.tesla.values import CarControllerParams, TeslaFlags
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel


def get_safety_CP(hw1=False):
  # We use the TESLA_MODEL_Y platform for lateral limiting to match safety
  # A Model 3 at 40 m/s using the Model Y limits sees a <0.3% difference in max angle (from curvature factor)
  from openpilot.selfdrive.car.tesla.interface import CarInterface
  if hw1:
    # match safety: Tesla's owner's manuals give the 2018 Model S 2.05 turns of the wheel and the first 2016s 2.45. later 2016s may
    # have the quicker steering too, and look the same here, so the limit takes that much off the ratio
    CP = CarInterface.get_non_essential_params("TESLA_MODEL_S_HW1")
    CP.steerRatio = 11.7
    return CP
  return CarInterface.get_non_essential_params("TESLA_MODEL_Y")


class CarController(CarControllerBase):
  def __init__(self, dbc_name, CP, VM):
    self.CP = CP
    self.frame = 0
    self.apply_angle_last = 0
    self.lat_active_last = False
    self.packer = CANPacker(dbc_name)
    self.tesla_can = TeslaCAN(self.packer)

    # Vehicle model used for lateral limiting
    self.VM = VehicleModel(get_safety_CP(hw1=bool(CP.flags & TeslaFlags.HW1)))

  def update(self, CC, CS, now_nanos, frogpilot_toggles):

    actuators = CC.actuators
    can_sends = []

    # Tesla EPS enforces disabling steering on heavy lateral override force.
    # When enabling in a tight curve, we wait until user reduces steering force to start steering.
    # Canceling is done on rising edge and is handled generically with CC.cruiseControl.cancel
    lat_active = CC.latActive and CS.hands_on_level < 3

    if self.frame % 2 == 0:
      # with the wheel past the lateral accel limit, safety blocks both its angle and a jump back to the limit. wait for it to be back inside
      max_angle = get_max_angle_vm(max(CS.out.vEgoRaw, 1), self.VM, CarControllerParams)
      lat_active = lat_active and (self.lat_active_last or abs(CS.out.steeringAngleDeg) < max_angle)

      # safety resets to its measured angle until controls are allowed, so send one more inactive command to start in sync
      lat_active, self.lat_active_last = lat_active and self.lat_active_last, lat_active

      # Angular rate limit based on speed
      self.apply_angle_last = apply_steer_angle_limits_vm(actuators.steeringAngleDeg, self.apply_angle_last, CS.out.vEgoRaw, CS.out.steeringAngleDeg,
                                                          lat_active, CarControllerParams, self.VM)

      can_sends.append(self.tesla_can.create_steering_control(self.apply_angle_last, lat_active))

    # HW1 has no APS_eacMonitor
    if self.frame % 10 == 0 and not self.CP.flags & TeslaFlags.HW1:
      can_sends.append(self.tesla_can.create_steering_allowed())

    # Longitudinal control
    if self.CP.openpilotLongitudinalControl:
      if self.frame % 4 == 0:
        state = 13 if CC.cruiseControl.cancel else 4  # 4=ACC_ON, 13=ACC_CANCEL_GENERIC_SILENT
        accel = float(np.clip(actuators.accel, CarControllerParams.ACCEL_MIN, CarControllerParams.ACCEL_MAX))
        cntr = (self.frame // 4) % 8
        can_sends.append(self.tesla_can.create_longitudinal_command(state, accel, cntr, CS.out.vEgo, CC.longActive))

    else:
      # Increment counter so cancel is prioritized even without openpilot longitudinal
      if CC.cruiseControl.cancel:
        cntr = (CS.das_control["DAS_controlCounter"] + 1) % 8
        can_sends.append(self.tesla_can.create_longitudinal_command(13, 0, cntr, CS.out.vEgo, False))

    # TODO: HUD control
    new_actuators = actuators.as_builder()
    new_actuators.steeringAngleDeg = self.apply_angle_last

    self.frame += 1
    return new_actuators, can_sends
