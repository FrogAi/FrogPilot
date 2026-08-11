from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car import get_safety_config
from openpilot.selfdrive.car.byd.values import CAR
from openpilot.selfdrive.car.interfaces import CarInterfaceBase


class CarInterface(CarInterfaceBase):

  @staticmethod
  def _get_params(ret, candidate, fingerprint, car_fw, experimental_long, docs):
    ret.carName = "byd"

    ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.byd)]

    # Releases only record on it, since no drive shows FrogPilot steering one at freeway speed
    if candidate == CAR.BYD_ATTO_3:
      ret.dashcamOnly = docs or Params().get_bool("IsReleaseBranch")

    ret.steerControlType = car.CarParams.SteerControlType.angle
    ret.steerActuatorDelay = 0.2
    ret.steerLimitTimer = 0.4

    # WHEELSPEED_CLEAN at 0.1 kph/LSB reads 1.45x the GPS speed. safety uses it as is
    ret.wheelSpeedFactor = 0.69

    ret.radarUnavailable = True
    ret.experimentalLongitudinalAvailable = False

    return ret

  # returns a car.CarState
  def _update(self, c):
    ret = self.CS.update(self.cp, self.cp_cam)

    ret.events = self.create_common_events(ret).to_msg()

    return ret
