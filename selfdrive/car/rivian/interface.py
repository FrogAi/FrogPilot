from cereal import car
from openpilot.selfdrive.car import get_safety_config
from openpilot.selfdrive.car.interfaces import CarInterfaceBase
from openpilot.selfdrive.car.rivian.values import RivianFlags, RivianSafetyFlags


class CarInterface(CarInterfaceBase):

  @staticmethod
  def _get_params(ret, candidate, fingerprint, car_fw, experimental_long, docs):
    ret.carName = "rivian"

    ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.rivian)]

    # GEN2 (2025+) doesn't have SCCM_WheelTouch on the bus
    if 0x321 not in fingerprint[0]:
      ret.flags |= RivianFlags.GEN2.value

    # GEN2 is only recorded, comma doesn't list it as supported
    ret.dashcamOnly = not docs and bool(ret.flags & RivianFlags.GEN2)

    ret.steerActuatorDelay = 0.15
    ret.steerLimitTimer = 0.4
    CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    ret.steerControlType = car.CarParams.SteerControlType.torque
    ret.radarUnavailable = True

    # TODO is GEN2 the same?
    ret.experimentalLongitudinalAvailable = docs or not (ret.flags & RivianFlags.GEN2)
    if experimental_long and ret.experimentalLongitudinalAvailable:
      ret.openpilotLongitudinalControl = True
      ret.safetyConfigs[0].safetyParam |= RivianSafetyFlags.LONG_CONTROL.value

    ret.longitudinalActuatorDelay = 0.35
    ret.stopAccel = 0

    return ret

  # returns a car.CarState
  def _update(self, c):
    ret = self.CS.update(self.cp, self.cp_cam, self.cp_adas)

    ret.events = self.create_common_events(ret).to_msg()

    return ret
