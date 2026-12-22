from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car import get_safety_config
from openpilot.selfdrive.car.interfaces import CarInterfaceBase


class CarInterface(CarInterfaceBase):

  @staticmethod
  def _get_params(ret, candidate, fingerprint, car_fw, experimental_long, docs):
    ret.carName = "psa"

    ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.psa)]

    # Releases only record on it, since no drive shows FrogPilot steering one at freeway speed
    ret.dashcamOnly = docs or Params().get_bool("IsReleaseBranch")

    ret.steerActuatorDelay = 0.3
    ret.steerLimitTimer = 0.1
    ret.steerAtStandstill = True

    ret.steerControlType = car.CarParams.SteerControlType.angle
    ret.radarUnavailable = True

    ret.experimentalLongitudinalAvailable = False

    return ret

  # returns a car.CarState
  def _update(self, c):
    ret = self.CS.update(self.cp, self.cp_cam, self.cp_adas)

    ret.events = self.create_common_events(ret).to_msg()

    return ret
