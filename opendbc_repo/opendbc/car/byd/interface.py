from opendbc.car import get_safety_config, structs
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.byd.carcontroller import CarController
from opendbc.car.byd.carstate import CarState
from opendbc.car.byd.values import CAR


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController

  @staticmethod
  def _get_params(ret: structs.CarParams, candidate, fingerprint, car_fw, alpha_long, is_release, docs) -> structs.CarParams:
    ret.brand = "byd"

    ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.byd)]

    # Releases only record on these, since no drive shows FrogPilot steering one at freeway speed
    if candidate in (CAR.BYD_ATTO_3,) and is_release:
      ret.dashcamOnly = True

    ret.steerControlType = structs.CarParams.SteerControlType.angle
    ret.steerActuatorDelay = 0.2
    ret.steerLimitTimer = 0.4

    # WHEELSPEED_CLEAN at 0.1 kph/LSB reads 1.45x the GPS speed. safety uses it as is
    ret.wheelSpeedFactor = 0.69

    ret.radarUnavailable = True
    ret.alphaLongitudinalAvailable = False

    return ret
