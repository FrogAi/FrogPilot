from cereal import car
from panda import Panda
from openpilot.common.params import Params
from openpilot.selfdrive.car import get_safety_config
from openpilot.selfdrive.car.interfaces import CarInterfaceBase
from openpilot.selfdrive.car.volkswagen.values import CAR, DBC, CanBus, CarControllerParams, NetworkLocation, TransmissionType, GearShifter, VolkswagenFlags

ButtonType = car.CarState.ButtonEvent.Type
EventName = car.CarEvent.EventName


class CarInterface(CarInterfaceBase):
  def __init__(self, CP, CarController, CarState):
    super().__init__(CP, CarController, CarState)

    if CP.networkLocation == NetworkLocation.fwdCamera:
      self.cp_ext = self.cp
    else:
      self.cp_ext = self.cp_cam

  @staticmethod
  def _get_params(ret, candidate: CAR, fingerprint, car_fw, experimental_long, docs):
    ret.carName = "volkswagen"
    ret.radarUnavailable = DBC[candidate]["radar"] is None

    CAN = CanBus(fingerprint=fingerprint)

    if ret.flags & VolkswagenFlags.PQ:
      # Set global PQ35/PQ46/NMS parameters
      safety_configs = [get_safety_config(car.CarParams.SafetyModel.volkswagenPq)]
      ret.enableBsm = 0x3BA in fingerprint[0]  # SWA_1

      if 0x440 in fingerprint[0] or docs:  # Getriebe_1
        ret.transmissionType = TransmissionType.automatic
      else:
        ret.transmissionType = TransmissionType.manual

      if any(msg in fingerprint[1] for msg in (0x1A0, 0xC2)):  # Bremse_1, Lenkwinkel_1
        ret.networkLocation = NetworkLocation.gateway
      else:
        ret.networkLocation = NetworkLocation.fwdCamera

      # On release, the PQ port is in dashcam-only mode due to a fixed six-minute maximum timer on HCA steering. An unsupported
      # EPS flash update to work around this timer, and enable steering down to zero, is available from:
      #   https://github.com/pd0wm/pq-flasher
      # It is documented in a four-part blog series:
      #   https://blog.willemmelching.nl/carhacking/2022/01/02/vw-part1/
      # Panda ALLOW_DEBUG firmware required.
      ret.dashcamOnly = docs or Params().get_bool("IsReleaseBranch")

    elif ret.flags & (VolkswagenFlags.MEB | VolkswagenFlags.MQB_EVO):
      # Set global MEB and MQB Evo parameters
      if ret.flags & VolkswagenFlags.MQB_EVO:
        safety_configs = [get_safety_config(car.CarParams.SafetyModel.noOutput)]
        ret.transmissionType = TransmissionType.automatic
      else:
        safety_configs = [get_safety_config(car.CarParams.SafetyModel.volkswagenMeb)]
        ret.transmissionType = TransmissionType.direct
      if ret.flags & VolkswagenFlags.MEB_GEN2:
        safety_configs[0].safetyParam |= Panda.FLAG_VOLKSWAGEN_MEB_ALT_CRC

      ret.steerControlType = car.CarParams.SteerControlType.curvature
      ret.steerAtStandstill = True

      ret.lateralTuning.init('pid')
      ret.lateralTuning.pid.kpBP = [10., 40.]
      ret.lateralTuning.pid.kpV = [0., 1.45]
      ret.lateralTuning.pid.kiBP = [10., 40.]
      ret.lateralTuning.pid.kiV = [0., 0.12]
      ret.lateralTuning.pid.kf = 1.

      if any(msg in fingerprint[CAN.alt] for msg in (0x520, 0x86, 0xFD, 0x13D)):  # Airbag_02, LWI_01, ESP_21, QFK_01
        ret.networkLocation = NetworkLocation.gateway
      else:
        ret.networkLocation = NetworkLocation.fwdCamera
        ret.radarUnavailable = True

      ret.enableBsm = 0x24C in fingerprint[CAN.pt]  # MEB_Side_Assist_01
      ret.radarTimeStep = 0.04  # MEB_Distance_01 is sent at 25Hz

      if 0x25D in fingerprint[CAN.pt] and ret.flags & VolkswagenFlags.MEB:  # KLR_01
        ret.flags |= VolkswagenFlags.STOCK_KLR_PRESENT.value
      if 0x3DC in fingerprint[CAN.pt]:  # Gateway_73
        ret.flags |= VolkswagenFlags.ALT_GEAR.value

      # Releases leave the button out, since no log shows a press of it on one of these cars
      if ret.flags & VolkswagenFlags.MEB and not Params().get_bool("IsReleaseBranch"):
        ret.flags |= VolkswagenFlags.TRAVEL_ASSIST_BUTTON.value
        safety_configs[0].safetyParam |= Panda.FLAG_VOLKSWAGEN_MEB_TRAVEL_ASSIST_BUTTON

      # only allow gateway harness to escalate Emergency Assist
      ret.dashcamOnly = ret.networkLocation == NetworkLocation.fwdCamera and not docs

    else:
      # Set global MQB parameters
      safety_configs = [get_safety_config(car.CarParams.SafetyModel.volkswagen)]
      ret.enableBsm = 0x30F in fingerprint[0]  # SWA_01

      if 0xAD in fingerprint[0] or docs:  # Getriebe_11
        ret.transmissionType = TransmissionType.automatic
      elif 0x187 in fingerprint[0]:  # Motor_EV_01
        ret.transmissionType = TransmissionType.direct
      else:
        ret.transmissionType = TransmissionType.manual

      if any(msg in fingerprint[1] for msg in (0x40, 0x86, 0xB2, 0xFD)):  # Airbag_01, LWI_01, ESP_19, ESP_21
        ret.networkLocation = NetworkLocation.gateway
      else:
        ret.networkLocation = NetworkLocation.fwdCamera

      if 0x126 in fingerprint[2]:  # HCA_01
        ret.flags |= VolkswagenFlags.STOCK_HCA_PRESENT.value

    # Global lateral tuning defaults, can be overridden per-vehicle

    ret.steerLimitTimer = 0.4
    if ret.flags & VolkswagenFlags.PQ:
      ret.steerActuatorDelay = 0.2
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)
    elif ret.flags & (VolkswagenFlags.MEB | VolkswagenFlags.MQB_EVO):
      ret.steerActuatorDelay = 0.3
    else:
      ret.steerActuatorDelay = 0.1
      ret.lateralTuning.pid.kpBP = [0.]
      ret.lateralTuning.pid.kiBP = [0.]
      ret.lateralTuning.pid.kf = 0.00006
      ret.lateralTuning.pid.kpV = [0.6]
      ret.lateralTuning.pid.kiV = [0.2]

    # Global longitudinal tuning defaults, can be overridden per-vehicle

    if ret.flags & VolkswagenFlags.MEB:
      ret.openpilotLongitudinalControl = True
      ret.longitudinalActuatorDelay = 0.3
    elif not ret.flags & VolkswagenFlags.MQB_EVO:
      ret.experimentalLongitudinalAvailable = ret.networkLocation == NetworkLocation.gateway or docs
      if experimental_long and ret.experimentalLongitudinalAvailable:
        ret.openpilotLongitudinalControl = True
        safety_configs[0].safetyParam |= Panda.FLAG_VOLKSWAGEN_LONG_CONTROL
        if ret.transmissionType == TransmissionType.manual:
          ret.minEnableSpeed = 4.5

    # No recording shows the Golf Mk8's and Octavia Mk4's messages, and they have no safety mode
    if ret.flags & VolkswagenFlags.MQB_EVO:
      ret.dashcamOnly = True

    ret.pcmCruise = not ret.openpilotLongitudinalControl
    ret.stopAccel = -0.55
    ret.autoResumeSng = ret.minEnableSpeed == -1

    if CAN.pt >= 4 and ret.flags & (VolkswagenFlags.MEB | VolkswagenFlags.MQB_EVO):
      safety_configs.insert(0, get_safety_config(car.CarParams.SafetyModel.noOutput))
    ret.safetyConfigs = safety_configs

    return ret

  # returns a car.CarState
  def _update(self, c):
    ret = self.CS.update(self.cp, self.cp_cam, self.cp_ext, self.CP.transmissionType)

    events = self.create_common_events(ret, extra_gears=[GearShifter.eco, GearShifter.sport, GearShifter.manumatic],
                                       pcm_enable=not self.CS.CP.openpilotLongitudinalControl,
                                       enable_buttons=(ButtonType.setCruise, ButtonType.resumeCruise))

    # Low speed steer alert hysteresis logic
    if (self.CP.minSteerSpeed - 1e-3) > CarControllerParams.DEFAULT_MIN_STEER_SPEED and ret.vEgo < (self.CP.minSteerSpeed + 1.):
      self.low_speed_alert = True
    elif ret.vEgo > (self.CP.minSteerSpeed + 2.):
      self.low_speed_alert = False
    if self.low_speed_alert:
      events.add(EventName.belowSteerSpeed)

    if self.CS.CP.openpilotLongitudinalControl:
      if ret.vEgo < self.CP.minEnableSpeed + 0.5:
        events.add(EventName.belowEngageSpeed)
      if c.enabled and ret.vEgo < self.CP.minEnableSpeed:
        events.add(EventName.speedTooLow)

    if self.CC.eps_timer_soft_disable_alert:
      events.add(EventName.steerTimeLimit)

    ret.events = events.to_msg()

    return ret

