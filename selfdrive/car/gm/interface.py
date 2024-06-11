#!/usr/bin/env python3
import numpy as np
from cereal import car
from math import fabs, exp
from panda import Panda

from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car import create_button_events, get_safety_config
from openpilot.selfdrive.car.gm.carcontroller import hands_back_to_slow, ignores_gas, taps_pedal_at_stop
from openpilot.selfdrive.car.gm.radar_interface import RADAR_HEADER_MSG, CAMERA_DATA_HEADER_MSG
from openpilot.selfdrive.car.gm.values import CAR, CC_LONG_CAR, CC_ONLY_CAR, MODIFIED_CARS, NO_CAMERA_CAR, PEDAL_CAR, PEDAL_HELD_CAR, SDGM_CAR, STOCK_CARS, \
                                              CruiseButtons, CarControllerParams, GMFlags, GMSafetyFlags, EV_CAR, CAMERA_ACC_CAR, ALT_ACCS, ASCM_INT, CanBus
from openpilot.selfdrive.car.interfaces import CarInterfaceBase, TorqueFromLateralAccelCallbackType, LateralAccelFromTorqueCallbackType

from openpilot.frogpilot.selfdrive.car.tunes import frogpilot_gm_tune

ButtonType = car.CarState.ButtonEvent.Type
EventName = car.CarEvent.EventName
GearShifter = car.CarState.GearShifter
TransmissionType = car.CarParams.TransmissionType
NetworkLocation = car.CarParams.NetworkLocation
BUTTONS_DICT = {CruiseButtons.RES_ACCEL: ButtonType.accelCruise, CruiseButtons.DECEL_SET: ButtonType.decelCruise,
                CruiseButtons.MAIN: ButtonType.altButton3, CruiseButtons.CANCEL: ButtonType.cancel}


NON_LINEAR_TORQUE_PARAMS = {
  CAR.CHEVROLET_BOLT_EUV: [2.6531724862969748, 1.0, 0.1919764879840985, 0.009054123646805178],
  CAR.GMC_ACADIA: [4.78003305, 1.0, 0.3122, 0.05591772],
  CAR.CHEVROLET_SILVERADO: [3.29974374, 1.0, 0.25571356, 0.0465122]
}

# OPGM variables
CC_LONG_MIN_SPEED = 22 * CV.MPH_TO_MS  # m/s, a Bolt's cruise can hold 0.8 mph under its set speed and dips on hills, so it's under the 24 mph to turn on at

RESUME_ALERT_DELAY = 1.  # s, GM's own cruise let go of every logged stop within 0.13 s of the driver's gas, so this leaves the tap room


class CarInterface(CarInterfaceBase):
  # OPGM variables
  def __init__(self, CP, CarController, CarState):
    super().__init__(CP, CarController, CarState)

    self.resume_frames = 0

    # FrogPilot variables
    self.stuck_frames = 0

  @staticmethod
  def get_pid_accel_limits(CP, current_speed, cruise_speed):
    return CarControllerParams.ACCEL_MIN, CarControllerParams.ACCEL_MAX

  # Determined by iteratively plotting and minimizing error for f(angle, speed) = steer.
  @staticmethod
  def get_steer_feedforward_volt(desired_angle, v_ego):
    desired_angle *= 0.02904609
    sigmoid = desired_angle / (1 + fabs(desired_angle))
    return 0.10006696 * sigmoid * (v_ego + 3.12485927)

  def get_steer_feedforward_function(self):
    if self.CP.carFingerprint in (CAR.CHEVROLET_VOLT, CAR.CHEVROLET_VOLT_ASCM, CAR.CHEVROLET_VOLT_CC, CAR.CHEVROLET_VOLT_MODIFIED):
      return self.get_steer_feedforward_volt
    else:
      return CarInterfaceBase.get_steer_feedforward_default

  def get_lataccel_torque_siglin(self) -> tuple[list[float], np.ndarray]:

    def torque_from_lateral_accel_siglin_func(lateral_acceleration: float) -> float:
      # The "lat_accel vs torque" relationship is assumed to be the sum of "sigmoid + linear" curves
      # An important thing to consider is that the slope at 0 should be > 0 (ideally >1)
      # This has big effect on the stability about 0 (noise when going straight)
      non_linear_torque_params = NON_LINEAR_TORQUE_PARAMS.get(self.CP.carFingerprint)
      assert non_linear_torque_params, "The params are not defined"
      a, b, c, d = non_linear_torque_params
      sig_input = a * lateral_acceleration
      sig = np.sign(sig_input) * (1 / (1 + exp(-fabs(sig_input))) - 0.5)
      steer_torque = (sig * b) + (lateral_acceleration * c) + d
      return float(steer_torque)

    lataccel_values = np.arange(-5.0, 5.0, 0.01)
    torque_values = [torque_from_lateral_accel_siglin_func(x) for x in lataccel_values]
    assert min(torque_values) < -1 and max(torque_values) > 1, "The torque values should cover the range [-1, 1]"
    return torque_values, lataccel_values

  def torque_from_lateral_accel(self) -> TorqueFromLateralAccelCallbackType:
    if self.CP.carFingerprint in NON_LINEAR_TORQUE_PARAMS:
      torque_values, lataccel_values = self.get_lataccel_torque_siglin()

      def torque_from_lateral_accel_siglin(lateral_acceleration: float, torque_params: car.CarParams.LateralTorqueTuning):
        return np.interp(lateral_acceleration, lataccel_values, torque_values)
      return torque_from_lateral_accel_siglin
    else:
      return self.torque_from_lateral_accel_linear

  def lateral_accel_from_torque(self) -> LateralAccelFromTorqueCallbackType:
    if self.CP.carFingerprint in NON_LINEAR_TORQUE_PARAMS:
      torque_values, lataccel_values = self.get_lataccel_torque_siglin()

      def lateral_accel_from_torque_siglin(torque: float, torque_params: car.CarParams.LateralTorqueTuning):
        return np.interp(torque, torque_values, lataccel_values)
      return lateral_accel_from_torque_siglin
    else:
      return self.lateral_accel_from_torque_linear

  @staticmethod
  def _get_params(ret, candidate, fingerprint, car_fw, experimental_long, docs):
    # OPGM variables
    candidate = STOCK_CARS.get(candidate, candidate)
    is_release = docs or Params().get_bool("IsReleaseBranch")

    # With the harness at the ASCM, the ASCM's messages are on the camera bus. The OBD-II harness puts the chassis bus there, with an 8-byte 0x180
    if candidate == CAR.CHEVROLET_VOLT and {0x180: 4, 0x2CB: 8, 0x370: 6}.items() <= fingerprint[CanBus.CAMERA].items():
      candidate = CAR.CHEVROLET_VOLT_ASCM
      ret.carFingerprint = candidate

    ret.carName = "gm"
    ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.gm)]
    ret.autoResumeSng = False
    ret.enableBsm = 0x142 in fingerprint[CanBus.POWERTRAIN]

    if candidate in EV_CAR:
      ret.transmissionType = TransmissionType.direct
      ret.safetyConfigs[0].safetyParam |= GMSafetyFlags.EV.value
    else:
      ret.transmissionType = TransmissionType.automatic

    ret.longitudinalTuning.kiBP = [5., 35.]

    if candidate in (CAMERA_ACC_CAR | SDGM_CAR | ASCM_INT):
      ret.experimentalLongitudinalAvailable = candidate not in (SDGM_CAR | ALT_ACCS | ASCM_INT)
      ret.networkLocation = NetworkLocation.fwdCamera
      ret.radarUnavailable = True  # no radar
      ret.pcmCruise = True
      ret.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_HW_CAM
      ret.minEnableSpeed = -1. if candidate in (SDGM_CAR | ALT_ACCS) else 5 * CV.KPH_TO_MS
      ret.minSteerSpeed = 10 * CV.KPH_TO_MS
      if candidate in ASCM_INT:
        ret.minSteerSpeed = 7 * CV.MPH_TO_MS
        ret.safetyConfigs[0].safetyParam |= GMSafetyFlags.NO_ACCELERATOR_POS.value

      # Tuning for experimental long
      ret.longitudinalTuning.kiV = [2.0, 1.5]

      if experimental_long and ret.experimentalLongitudinalAvailable:
        ret.pcmCruise = False
        ret.openpilotLongitudinalControl = True
        ret.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_HW_CAM_LONG

    else:  # ASCM, OBD-II harness
      ret.openpilotLongitudinalControl = True
      ret.networkLocation = NetworkLocation.gateway
      # LRR messages can take up to a few seconds to start sending after ignition, check camera data as well which starts earlier
      ret.radarUnavailable = RADAR_HEADER_MSG not in fingerprint[CanBus.OBSTACLE] and CAMERA_DATA_HEADER_MSG not in fingerprint[CanBus.OBSTACLE] and not docs
      ret.pcmCruise = False  # stock non-adaptive cruise control is kept off
      # supports stop and go, but initial engage must (conservatively) be above 18mph
      ret.minEnableSpeed = 18 * CV.MPH_TO_MS
      ret.minSteerSpeed = 7 * CV.MPH_TO_MS

      # Tuning
      ret.longitudinalTuning.kiV = [2.4, 1.5]

    # These cars have been put into dashcam only due to both a lack of users and test coverage.
    # These cars likely still work fine. Once a user confirms each car works and a test route is
    # added to selfdrive/car/tests/routes.py, we can remove it from this list.
    ret.dashcamOnly = (candidate in {CAR.CADILLAC_ATS, CAR.HOLDEN_ASTRA, CAR.CHEVROLET_MALIBU, CAR.BUICK_REGAL} or
                       (ret.networkLocation == NetworkLocation.gateway and ret.radarUnavailable)) and is_release

    # FrogPilot variables
    if candidate == CAR.CHEVROLET_VOLT and fingerprint[CanBus.CAMERA].get(0x180) == 4:
      # On the camera harness, the brake commands reach the car only with the pedal's setup
      ret.dashcamOnly = True

    # Releases only record on these, since no drive shows FrogPilot steering one at freeway speed
    if candidate in (CAR.CADILLAC_CT6_CC, CAR.CADILLAC_ESCALADE_ESV_2016_CAD, CAR.CADILLAC_XT5_CC, CAR.CHEVROLET_MALIBU_CC, CAR.CHEVROLET_TRAILBLAZER_CC,
                     CAR.CHEVROLET_VOLT_ASCM, CAR.GMC_YUKON) and is_release:
      ret.dashcamOnly = True

    # Start with a baseline tuning for all GM vehicles. Override tuning as needed in each model section below.
    ret.lateralTuning.pid.kiBP, ret.lateralTuning.pid.kpBP = [[0.], [0.]]
    ret.lateralTuning.pid.kpV, ret.lateralTuning.pid.kiV = [[0.2], [0.00]]
    ret.lateralTuning.pid.kf = 0.00004   # full torque for 20 deg at 80mph means 0.00007818594
    ret.steerActuatorDelay = 0.1  # Default delay, not measured yet

    ret.steerLimitTimer = 0.4
    ret.radarTimeStep = 0.0667  # GM radar runs at 15Hz instead of standard 20Hz
    ret.longitudinalActuatorDelay = 0.5  # large delay to initially start braking

    if candidate in (CAR.CHEVROLET_VOLT, CAR.CHEVROLET_VOLT_ASCM, CAR.CHEVROLET_VOLT_CC):
      ret.lateralTuning.pid.kpBP = [0., 40.]
      ret.lateralTuning.pid.kpV = [0., 0.17]
      ret.lateralTuning.pid.kiBP = [0.]
      ret.lateralTuning.pid.kiV = [0.]
      ret.lateralTuning.pid.kf = 1.  # get_steer_feedforward_volt()
      ret.steerActuatorDelay = 0.2

    elif candidate == CAR.GMC_ACADIA:
      ret.minEnableSpeed = -1.  # engage speed is decided by pcm
      ret.steerActuatorDelay = 0.2
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate in (CAR.BUICK_LACROSSE, CAR.BUICK_REGAL, CAR.CADILLAC_ATS, CAR.CHEVROLET_MALIBU, CAR.HOLDEN_ASTRA):
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate == CAR.CADILLAC_ESCALADE:
      ret.minEnableSpeed = -1.  # engage speed is decided by pcm
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate in (CAR.CADILLAC_ESCALADE_ESV, CAR.CADILLAC_ESCALADE_ESV_2016_CAD, CAR.CADILLAC_ESCALADE_ESV_2019):
      ret.minEnableSpeed = -1.  # engage speed is decided by pcm

      if candidate in (CAR.CADILLAC_ESCALADE_ESV, CAR.CADILLAC_ESCALADE_ESV_2016_CAD):
        ret.lateralTuning.pid.kiBP, ret.lateralTuning.pid.kpBP = [[10., 41.0], [10., 41.0]]
        ret.lateralTuning.pid.kpV, ret.lateralTuning.pid.kiV = [[0.13, 0.24], [0.01, 0.02]]
        ret.lateralTuning.pid.kf = 0.000045
      else:
        ret.steerActuatorDelay = 0.2
        CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate == CAR.CHEVROLET_BOLT_EUV:
      ret.steerActuatorDelay = 0.2
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate == CAR.CHEVROLET_SILVERADO:
      # On the Bolt, the ECM and camera independently check that you are either above 5 kph or at a stop
      # with foot on brake to allow engagement, but this platform only has that check in the camera.
      # TODO: check if this is split by EV/ICE with more platforms in the future
      if ret.openpilotLongitudinalControl:
        ret.minEnableSpeed = -1.
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate == CAR.CHEVROLET_EQUINOX:
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate in (CAR.CHEVROLET_TRAILBLAZER, CAR.CHEVROLET_TRAX):
      ret.steerActuatorDelay = 0.2
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate == CAR.CADILLAC_XT4:
      ret.steerActuatorDelay = 0.2
      ret.minSteerSpeed = 30 * CV.MPH_TO_MS
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate == CAR.CHEVROLET_VOLT_2019:
      ret.steerActuatorDelay = 0.2
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate in (CAR.BUICK_BABYENCLAVE, CAR.CHEVROLET_TRAVERSE):
      ret.steerActuatorDelay = 0.2
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    elif candidate == CAR.GMC_YUKON:
      ret.steerActuatorDelay = 0.2
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    # OPGM variables
    if candidate == CAR.CHEVROLET_VOLT:
      # Only a Volt on the camera harness takes the pedal. The gateway harness puts the chassis bus, which sends an 8-byte 0x180, on bus 2,
      # and a Volt with nothing on bus 2 can't be told apart
      pedal_allowed = fingerprint[CanBus.CAMERA].get(0x180) != 8 and len(fingerprint[CanBus.CAMERA]) > 0
    else:
      pedal_allowed = (candidate in CAMERA_ACC_CAR and (candidate in EV_CAR or candidate not in CC_ONLY_CAR) and
                       (candidate in CC_ONLY_CAR or experimental_long))

    # Releases leave out PEDAL_HELD_CAR, since no drive shows the pedal pulling one away from a stop
    pedal_car = candidate in PEDAL_CAR or (candidate in PEDAL_HELD_CAR and not is_release)
    pedal_fitted = 0x201 in fingerprint[CanBus.POWERTRAIN]
    has_pedal = pedal_allowed and pedal_car and pedal_fitted

    if has_pedal:
      ret.autoResumeSng = True
      ret.openpilotLongitudinalControl = True
      ret.pcmCruise = False

      ret.flags |= GMFlags.HAS_PEDAL.value
      ret.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_GAS_INTERCEPTOR

      if candidate in CC_ONLY_CAR:
        ret.experimentalLongitudinalAvailable = False

        ret.minEnableSpeed = -1.

        ret.flags |= GMFlags.PEDAL_LONG.value
        ret.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_NO_ACC
        ret.safetyConfigs[0].safetyParam &= ~Panda.FLAG_GM_HW_CAM_LONG

        ret.longitudinalTuning.kiBP = [0.]
        ret.longitudinalTuning.kiV = [0.]
      else:
        ret.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_HW_CAM_LONG

      if candidate == CAR.CHEVROLET_VOLT:
        # openpilot sends the Volt's own ACC commands through the camera harness, under the ASCM Volt's gas, regen, and brake limits
        ret.dashcamOnly = False
        ret.radarUnavailable = True  # no radar

        # OPGM's: engaging from a stop. On release builds a Volt without a pedal keeps stock's 18 mph
        ret.minEnableSpeed = -1.

        ret.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_HW_ASCM_LONG | Panda.FLAG_GM_HW_CAM

        ret.networkLocation = NetworkLocation.fwdCamera

    elif candidate in CC_ONLY_CAR:
      ret.pcmCruise = True

      ret.longitudinalActuatorDelay = 1.
      ret.minEnableSpeed = 24 * CV.MPH_TO_MS

      ret.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_NO_ACC

      if candidate == CAR.CHEVROLET_SUBURBAN_CC:
        ret.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_NO_ACC_PCM_CRUISE

      ret.longitudinalTuning.kiBP = [0.]
      ret.longitudinalTuning.kiV = frogpilot_gm_tune.CRUISE_KI_V

      # Releases only offer it on CC_LONG_CAR, since no drive shows the others' cruise taking openpilot's presses
      if candidate not in CC_LONG_CAR and is_release:
        ret.experimentalLongitudinalAvailable = False
        ret.openpilotLongitudinalControl = False

        ret.safetyConfigs[0].safetyParam &= ~Panda.FLAG_GM_HW_CAM_LONG
      elif experimental_long:
        ret.flags |= GMFlags.CC_LONG.value

    # Releases keep the minimum, since no drive shows a Volt's openpilot turning on below 18 mph
    if candidate == CAR.CHEVROLET_VOLT and not is_release:
      ret.minEnableSpeed = -1.

    if candidate in CC_ONLY_CAR:
      ret.steerActuatorDelay = 0.2

      # FrogPilot variables
      if candidate == CAR.CHEVROLET_VOLT_CC:
        ret.minSteerSpeed = 7 * CV.MPH_TO_MS  # comma's for the Volt, whose steering faulted just above 10 km/h
      else:
        CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    # OPGM variables
    # An empty fingerprint is a placeholder for docs and tests, not a car without a camera
    no_camera = (0x320 not in fingerprint[CanBus.CAMERA] and candidate in NO_CAMERA_CAR and candidate not in (ASCM_INT | SDGM_CAR) and
                 len(fingerprint[CanBus.POWERTRAIN]) > 0 and ret.networkLocation == NetworkLocation.fwdCamera)

    if no_camera:
      ret.flags |= GMFlags.NO_CAMERA.value

    # A Smart ASCM sends 0x2FF
    if (0x2FF in fingerprint[CanBus.POWERTRAIN] or no_camera or pedal_fitted) and candidate in MODIFIED_CARS:
      specs = MODIFIED_CARS[candidate].config.specs

      ret.centerToFront = specs.wheelbase * specs.centerToFrontRatio
      ret.mass = specs.mass
      ret.steerRatio = specs.steerRatio
      ret.tireStiffnessFactor = specs.tireStiffnessFactor
      ret.wheelbase = specs.wheelbase

      ret.carFingerprint = MODIFIED_CARS[candidate]

    # FrogPilot variables
    # Releases only record on these, since no drive shows FrogPilot steering one at freeway speed
    if candidate in (CAR.BUICK_BABYENCLAVE, CAR.CHEVROLET_TRAX, CAR.CHEVROLET_VOLT_CC):
      ret.dashcamOnly = is_release

    # All 23 logged 2017 Volts send 8 bytes on 0x121 and none of the 7 from 2018 send it. A 2018 given this couldn't leave a stop with its resume button
    # Releases leave it off, since no drive shows a 2017 pulling away by itself
    if fingerprint[CanBus.POWERTRAIN].get(0x121) == 8 and not is_release and ret.carFingerprint == CAR.CHEVROLET_VOLT:
      ret.flags |= GMFlags.SNG.value

    # Releases leave it off, since no drive on a hilly road shows one doing what openpilot asks
    if candidate not in CC_ONLY_CAR and not is_release:
      ret.flags |= GMFlags.USE_PITCH.value

    return ret

  # returns a car.CarState
  def _update(self, c):
    ret = self.CS.update(self.cp, self.cp_cam, self.cp_loopback)

    # Don't add event if transitioning from INIT, unless it's to an actual button
    if self.CS.cruise_buttons != CruiseButtons.UNPRESS or self.CS.prev_cruise_buttons != CruiseButtons.INIT:
      ret.buttonEvents = [
        *create_button_events(self.CS.cruise_buttons, self.CS.prev_cruise_buttons, BUTTONS_DICT,
                              unpressed_btn=CruiseButtons.UNPRESS),
        *create_button_events(self.CS.distance_button, self.CS.prev_distance_button,
                              {1: ButtonType.gapAdjustCruise})
      ]

    # The ECM allows enabling on falling edge of set, but only rising edge of resume
    events = self.create_common_events(ret, extra_gears=[GearShifter.sport, GearShifter.low,
                                                         GearShifter.eco, GearShifter.manumatic],
                                       pcm_enable=self.CP.pcmCruise, enable_buttons=(ButtonType.decelCruise,))
    if not self.CP.pcmCruise:
      if any(b.type == ButtonType.accelCruise and b.pressed for b in ret.buttonEvents):
        events.add(EventName.buttonEnable)

    # Enabling at a standstill with brake is allowed
    # TODO: verify 17 Volt can enable for the first time at a stop and allow for all GMs
    below_min_enable_speed = ret.vEgo < self.CP.minEnableSpeed or self.CS.moving_backward
    if below_min_enable_speed and not (ret.standstill and (ret.brake >= 20 or (ret.brakePressed and self.CP.carFingerprint in ASCM_INT)) and
                                       self.CP.networkLocation == NetworkLocation.fwdCamera):
      events.add(EventName.belowEngageSpeed)
    if ret.cruiseState.standstill and not self.CP.flags & (GMFlags.HAS_PEDAL | GMFlags.SNG):
      events.add(EventName.resumeRequired)
    if ret.vEgo < self.CP.minSteerSpeed:
      events.add(EventName.belowSteerSpeed)

    # OPGM variables
    # Lets go of the pedal and resets speed control while the car's own automatic braking acts, or the regen paddle is held at a stop
    if (ret.regenBraking or ret.stockAeb) and self.CP.flags & GMFlags.PEDAL_LONG:
      events.add(EventName.gasPressedOverride)

    if self.CP.flags & GMFlags.CC_LONG:
      # Within 1 mph of the speed it turns on at, openpilot hands back by canceling the car's cruise.
      # The driver can turn it off too, which needs no alert, and their brake turns it off before it reads as pressed
      cruise_canceled = not ret.cruiseState.enabled and self.CS.out.cruiseState.enabled and hands_back_to_slow(self.CP, c)
      handed_back = cruise_canceled and ret.vEgo < self.CP.minEnableSpeed + CV.MPH_TO_MS

      if handed_back or (ret.cruiseState.enabled and ret.vEgo < CC_LONG_MIN_SPEED):
        events.add(EventName.speedTooLow)

    # The pedal leaves a stop by itself, so only ask the driver when it didn't work
    if taps_pedal_at_stop(self.CP, c, ret):
      self.resume_frames += 1
    else:
      self.resume_frames = 0

    if self.resume_frames * DT_CTRL > RESUME_ALERT_DELAY:
      events.add(EventName.resumeRequired)

    # FrogPilot variables
    if self.CP.flags & GMFlags.SNG:
      # The car leaves a stop by itself, so only ask the driver when it didn't work. resume is only on while the car is in its hold
      wants_to_go = c.actuators.longControlState == car.CarControl.Actuators.LongControlState.pid or c.cruiseControl.resume

      if ret.standstill and ignores_gas(ret) and wants_to_go:
        self.stuck_frames += 1
      else:
        self.stuck_frames = 0

      if self.stuck_frames * DT_CTRL > RESUME_ALERT_DELAY:
        events.add(EventName.resumeRequired)

    ret.events = events.to_msg()

    return ret


# OPGM variables
NON_LINEAR_TORQUE_PARAMS.update({
  CAR.CHEVROLET_BOLT_2017: [2.24, 1.1, 0.28, 0.],
  CAR.CHEVROLET_BOLT_2018: NON_LINEAR_TORQUE_PARAMS[CAR.CHEVROLET_BOLT_EUV],
  CAR.CHEVROLET_BOLT_CC: NON_LINEAR_TORQUE_PARAMS[CAR.CHEVROLET_BOLT_EUV],
  CAR.CHEVROLET_BOLT_EUV_MODIFIED: NON_LINEAR_TORQUE_PARAMS[CAR.CHEVROLET_BOLT_EUV],
  CAR.CHEVROLET_SILVERADO_MODIFIED: NON_LINEAR_TORQUE_PARAMS[CAR.CHEVROLET_SILVERADO],
})
