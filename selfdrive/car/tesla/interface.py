from cereal import car
from panda import Panda
from openpilot.common.params import Params
from openpilot.selfdrive.car import get_safety_config
from openpilot.selfdrive.car.interfaces import CarInterfaceBase
from openpilot.selfdrive.car.tesla.radar_interface import BOSCH_RADAR_CAN_ADDR, BOSCH_RADAR_FREQ, RADAR_START_ADDR
from openpilot.selfdrive.car.tesla.values import CANBUS, TeslaFlags


class CarInterface(CarInterfaceBase):

  @staticmethod
  def _get_params(ret, candidate, fingerprint, car_fw, experimental_long, docs):
    ret.carName = "tesla"

    ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.tesla)]

    ret.steerLimitTimer = 0.4
    ret.steerActuatorDelay = 0.1
    ret.steerAtStandstill = True

    ret.steerControlType = car.CarParams.SteerControlType.angle

    # HW 2.5 vehicles are missing DAS_settings
    if 0x293 not in fingerprint[CANBUS.autopilot_party]:
      ret.flags |= TeslaFlags.MISSING_DAS_SETTINGS.value

    # Radar support is intended to work for:
    # - Tesla Model 3 vehicles built approximately mid-2017 through early-2021
    # - Tesla Model Y vehicles built approximately mid-2020 through early-2021
    # - Vehicles equipped with the Continental ARS4-B radar (used on HW2 / HW2.5 / early HW3)
    # - Radar CAN lines must be tapped and connected to CAN bus 1 (normally not used for tesla vehicles)
    ret.radarUnavailable = RADAR_START_ADDR not in fingerprint[1]
    if not ret.radarUnavailable:
      ret.radarTimeStep = 0.0625  # 16 Hz

    ret.experimentalLongitudinalAvailable = True
    if experimental_long:
      ret.openpilotLongitudinalControl = True
      ret.safetyConfigs[0].safetyParam |= Panda.FLAG_TESLA_LONG_CONTROL

    if ret.flags & TeslaFlags.HW1:
      ret.safetyConfigs[0].safetyParam |= Panda.FLAG_TESLA_HW1

      # Some cars don't have SDM1
      if 0x201 not in fingerprint[CANBUS.party]:
        ret.flags |= TeslaFlags.NO_SDM1.value

      ret.radarUnavailable = BOSCH_RADAR_CAN_ADDR not in fingerprint[1]
      if not ret.radarUnavailable:
        ret.radarTimeStep = 1 / BOSCH_RADAR_FREQ

      # Release support needs a drive on this build
      # Cars without Autopilot can have the same EPS firmware, but have no camera to send DAS_steeringControl
      ret.dashcamOnly = Params().get_bool("IsReleaseBranch") or 0x488 not in fingerprint[CANBUS.autopilot_party]
      return ret

    # Tesla expanded DAS_steeringControl->DAS_steeringControlType to 3 bits: first in the FSD 14 builds for HW4 around 10-26-2025,
    # then in the other HW4 builds around 03-02-2026, and for HW3 and HW2.5 with 2026.8.6 around 04-03-2026.
    # The values were pushed to the right by 1 bit and kept the same definitions, plus 4 = FSD was added.
    # These messages are only sent by the 3-bit firmware:
    # - HW3/HW4: DAS_redundantBrakingControl (0x489)
    # - HW2.5/HW3/HW4: DI_autonomyHealth (0x054)
    das_steering_3_bit = 0x489 in fingerprint[CANBUS.autopilot_party] or 0x054 in fingerprint[CANBUS.party]

    ret.dashcamOnly = not das_steering_3_bit and not docs  # the car's software needs to be updated

    return ret

  # returns a car.CarState
  def _update(self, c):
    ret = self.CS.update(self.cp, self.cp_cam)

    events = self.create_common_events(ret)

    if ret.invalidLkasSetting:
      events.add(car.CarEvent.EventName.invalidAutosteerSetting)

    ret.events = events.to_msg()

    return ret
