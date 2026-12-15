from opendbc.car import Bus, structs, get_safety_config, uds
from opendbc.car.toyota.carstate import CarState
from opendbc.car.toyota.carcontroller import CarController
from opendbc.car.toyota.radar_interface import RadarInterface
from opendbc.car.toyota.values import Ecu, CAR, DBC, MODIFIED_CARS, UNPLUGGED_DSU_CAR, ToyotaFlags, CarControllerParams, MIN_ACC_SPEED, \
                                                  EPS_SCALE, ToyotaSafetyFlags
from opendbc.car.disable_ecu import disable_ecu
from opendbc.car.interfaces import CarInterfaceBase

SteerControlType = structs.CarParams.SteerControlType
TransmissionType = structs.CarParams.TransmissionType


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController
  RadarInterface = RadarInterface

  DRIVABLE_GEARS = (structs.CarState.GearShifter.sport,)

  @staticmethod
  def get_pid_accel_limits(CP, current_speed, cruise_speed):
    return CarControllerParams(CP).ACCEL_MIN, CarControllerParams(CP).ACCEL_MAX

  @staticmethod
  def _get_params(ret: structs.CarParams, candidate, fingerprint, car_fw, alpha_long, is_release, docs) -> structs.CarParams:
    ret.brand = "toyota"

    # FrogPilot variables
    candidate = candidate.removesuffix("_MODIFIED")

    ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.toyota)]
    ret.safetyConfigs[0].safetyParam = EPS_SCALE[candidate]

    # BRAKE_MODULE is on a different address for these cars
    if DBC[candidate][Bus.pt] == "toyota_new_mc_pt_generated":
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.ALT_BRAKE.value

    if ret.flags & ToyotaFlags.SECOC.value:
      ret.secOcRequired = True
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.SECOC.value
      ret.dashcamOnly = is_release

    if ret.flags & ToyotaFlags.ANGLE_CONTROL:
      ret.steerControlType = SteerControlType.angle
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.LTA.value

      # LTA control can be more delayed and winds up more often
      ret.steerActuatorDelay = 0.18
      ret.steerLimitTimer = 0.8
    else:
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

      ret.steerActuatorDelay = 0.12  # Default delay, Prius has larger delay
      ret.steerLimitTimer = 0.4

    stop_and_go = bool(ret.flags & ToyotaFlags.TSS2)

    # In TSS2 cars, the camera does long control
    found_ecus = [fw.ecu for fw in car_fw]

    if Ecu.hybrid in found_ecus:
      ret.flags |= ToyotaFlags.HYBRID.value

    if candidate == CAR.TOYOTA_PRIUS:
      stop_and_go = True
      # Only give steer angle deadzone to for bad angle sensor prius
      for fw in car_fw:
        if fw.ecu == "eps" and not fw.fwVersion == b'8965B47060\x00\x00\x00\x00\x00\x00':
          ret.steerActuatorDelay = 0.25
          CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning, steering_angle_deadzone_deg=0.2)

        # FrogPilot variables
        # The steering rack of a 2021 or newer TSS2 car, swapped into this one
        if fw.ecu == "eps" and fw.fwVersion == b"8965B47070\x00\x00\x00\x00\x00\x00":
          ret.carFingerprint = MODIFIED_CARS[candidate]

    elif candidate in (CAR.LEXUS_RX, CAR.LEXUS_RX_TSS2):
      stop_and_go = True
      ret.wheelSpeedFactor = 1.035

    elif candidate in (CAR.TOYOTA_AVALON, CAR.TOYOTA_AVALON_2019, CAR.TOYOTA_AVALON_TSS2):
      # starting from 2019, all Avalon variants have stop and go
      # https://engage.toyota.com/static/images/toyota_safety_sense/TSS_Applicability_Chart.pdf
      stop_and_go = candidate != CAR.TOYOTA_AVALON

    elif candidate in (CAR.TOYOTA_CHR, CAR.TOYOTA_CAMRY, CAR.TOYOTA_SIENNA, CAR.LEXUS_CTH, CAR.LEXUS_LS, CAR.LEXUS_NX):
      # TODO: Some of these platforms are not advertised to have full range ACC, do they really all have sng?
      stop_and_go = True

    elif candidate == CAR.TOYOTA_GR_YARIS:
      ret.transmissionType = TransmissionType.manual

    ret.centerToFront = ret.wheelbase * 0.44

    # TODO: Some TSS-P platforms have BSM, but are flipped based on region or driving direction.
    # Detect flipped signals and enable for C-HR and others
    if 0x3F6 in fingerprint[0] and ret.flags & ToyotaFlags.TSS2:
      ret.flags |= ToyotaFlags.HAS_BSM.value

    ret.radarUnavailable = Bus.radar not in DBC[candidate]

    # since we don't yet parse radar on TSS2 radar-based ACC cars, gate longitudinal behind alpha toggle
    # the safety blocks the message that keeps a SecOC car's radar disabled
    if ret.flags & ToyotaFlags.RADAR_ACC and not ret.flags & ToyotaFlags.SECOC:
      ret.alphaLongitudinalAvailable = True

      if alpha_long:
        ret.flags |= ToyotaFlags.DISABLE_RADAR.value

    # openpilot longitudinal enabled by default:
    #  - TSS2 cars with camera sending ACC_CONTROL where we can block it
    # openpilot longitudinal behind alpha long toggle:
    #  - TSS2 radar ACC cars without SecOC (disables radar)

    ret.openpilotLongitudinalControl = ((bool(ret.flags & ToyotaFlags.TSS2) and not (ret.flags & ToyotaFlags.RADAR_ACC)) or
                                        bool(ret.flags & ToyotaFlags.DISABLE_RADAR.value))

    # FrogPilot variables
    if ret.flags & ToyotaFlags.DSU_HARNESS:
      ret.openpilotLongitudinalControl = True

      ret.carFingerprint = MODIFIED_CARS[candidate]

    if 0x2AA in fingerprint[0] and candidate in MODIFIED_CARS and ret.flags & ToyotaFlags.NO_DSU:
      ret.alphaLongitudinalAvailable = True

      ret.openpilotLongitudinalControl = alpha_long

      ret.flags &= ~ToyotaFlags.DISABLE_RADAR.value
      ret.flags |= ToyotaFlags.RADAR_FILTER.value

      ret.carFingerprint = MODIFIED_CARS[candidate]

      # Releases need it, since no drive shows a Camry whose radar sends 2 slowing below 15 mph as openpilot asks
      if candidate == CAR.TOYOTA_CAMRY and is_release:
        ret.flags |= ToyotaFlags.NEEDS_FULL_RANGE.value

    # Some Camrys' brakes may not answer at low speeds, and a SmartDSU hides which ones
    # On real drives, the cars with UNSUPPORTED_DSU follow 0x283, which a SmartDSU doesn't hold back
    if 0x2FF in fingerprint[0] and candidate in MODIFIED_CARS and not (candidate == CAR.TOYOTA_CAMRY and is_release) and \
       not ret.flags & ToyotaFlags.UNSUPPORTED_DSU:
      stop_and_go = True

      ret.alphaLongitudinalAvailable = bool(ret.flags & ToyotaFlags.NO_DSU)
      ret.openpilotLongitudinalControl = not ret.flags & ToyotaFlags.NO_DSU or alpha_long

      ret.flags &= ~(ToyotaFlags.DISABLE_RADAR | ToyotaFlags.DSU_HARNESS).value
      ret.flags |= ToyotaFlags.SMART_DSU.value

      ret.carFingerprint = MODIFIED_CARS[candidate]
    elif 0x283 not in fingerprint[0] and candidate in UNPLUGGED_DSU_CAR and car_fw and not docs and Ecu.dsu not in found_ecus:
      # Only the DSU sends 0x283, through a harness too, and it does so even when it misses the firmware query
      ret.openpilotLongitudinalControl = True
      stop_and_go = True

      ret.flags &= ~ToyotaFlags.DSU_HARNESS.value
      ret.flags |= ToyotaFlags.UNPLUGGED_DSU.value

      ret.carFingerprint = MODIFIED_CARS[candidate]

    ret.autoResumeSng = ret.openpilotLongitudinalControl

    if not ret.openpilotLongitudinalControl:
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.STOCK_LONGITUDINAL.value

    # min speed to enable ACC. if car can do stop and go, then set enabling speed
    # to a negative value, so it won't matter.
    ret.minEnableSpeed = -1. if stop_and_go else MIN_ACC_SPEED

    if ret.flags & ToyotaFlags.TSS2:
      ret.flags |= ToyotaFlags.RAISED_ACCEL_LIMIT.value

      # Hybrids have much quicker longitudinal actuator response
      if ret.flags & ToyotaFlags.HYBRID.value:
        ret.longitudinalActuatorDelay = 0.05

    # FrogPilot variables
    if 0x201 in fingerprint[0] and not ret.flags & ToyotaFlags.TSS2 and ret.openpilotLongitudinalControl:
      ret.flags |= ToyotaFlags.HAS_PEDAL.value
      ret.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.GAS_INTERCEPTOR.value

    return ret

  @staticmethod
  def init(CP, can_recv, can_send, communication_control=None):
    # disable radar if alpha longitudinal toggled on radar-ACC car
    if CP.flags & ToyotaFlags.DISABLE_RADAR.value:
      if communication_control is None:
        communication_control = bytes([uds.SERVICE_TYPE.COMMUNICATION_CONTROL, uds.CONTROL_TYPE.ENABLE_RX_DISABLE_TX, uds.MESSAGE_TYPE.NORMAL])
      disable_ecu(can_recv, can_send, bus=0, addr=0x750, sub_addr=0xf, com_cont_req=communication_control)

  @staticmethod
  def deinit(CP, can_recv, can_send):
    # re-enable radar if alpha longitudinal toggled on radar-ACC car
    communication_control = bytes([uds.SERVICE_TYPE.COMMUNICATION_CONTROL, uds.CONTROL_TYPE.ENABLE_RX_ENABLE_TX, uds.MESSAGE_TYPE.NORMAL])
    CarInterface.init(CP, can_recv, can_send, communication_control)
