from opendbc.car import Bus, get_safety_config, structs, uds
from opendbc.car.hyundai.hyundaicanfd import CanBus
from opendbc.car.hyundai.values import HyundaiFlags, CAR, CCNC_CAR, DBC, MODIFIED_CARS, STOCK_CARS, HyundaiSafetyFlags
from opendbc.car.hyundai.radar_interface import RADAR_START_ADDR
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.disable_ecu import disable_ecu
from opendbc.car.hyundai.carcontroller import CarController
from opendbc.car.hyundai.carstate import CarState
from opendbc.car.hyundai.radar_interface import RadarInterface

ButtonType = structs.CarState.ButtonEvent.Type
Ecu = structs.CarParams.Ecu

# Cancel button can sometimes be ACC pause/resume button, main button can also enable on some cars
ENABLE_BUTTONS = (ButtonType.accelCruise, ButtonType.decelCruise, ButtonType.cancel, ButtonType.mainCruise)


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController
  RadarInterface = RadarInterface

  DRIVABLE_GEARS = (structs.CarState.GearShifter.sport, structs.CarState.GearShifter.manumatic)

  @staticmethod
  def _get_params(ret: structs.CarParams, candidate, fingerprint, car_fw, alpha_long, is_release, docs) -> structs.CarParams:
    # FrogPilot variables
    candidate = STOCK_CARS.get(candidate, candidate)

    ret.brand = "hyundai"

    if ret.flags & HyundaiFlags.CANFD:
      # Shared configuration for CAN-FD cars

      # "LKA steering" if LKAS or LKAS_ALT messages are seen coming from the camera.
      # Generally means our LKAS message is forwarded to another ECU (commonly ADAS ECU)
      # that finally retransmits our steering command in LFA or LFA_ALT to the MDPS.
      # "LFA steering" if camera directly sends LFA to the MDPS
      cam_can = CanBus(None, fingerprint).CAM
      lka_steering = 0x50 in fingerprint[cam_can] or 0x110 in fingerprint[cam_can]
      CAN = CanBus(None, fingerprint, lka_steering)

      # longitudinal disables the ADAS ECU, which turns our angle into the MDPS's command
      ret.alphaLongitudinalAvailable = not (ret.flags & (HyundaiFlags.CANFD_ANGLE_STEERING | HyundaiFlags.CANFD_NO_RADAR_DISABLE))
      if lka_steering and Ecu.adas not in [fw.ecu for fw in car_fw]:
        # this needs to be figured out for cars without an ADAS ECU
        ret.alphaLongitudinalAvailable = False

      if 0x1ba in fingerprint[CAN.ECAN]:
        ret.flags |= HyundaiFlags.HAS_BSM.value

      # Check if the car is hybrid. Only HEV/PHEV cars have 0xFA on E-CAN.
      if 0xFA in fingerprint[CAN.ECAN]:
        ret.flags |= HyundaiFlags.HYBRID.value

      if lka_steering:
        # detect LKA steering
        ret.flags |= HyundaiFlags.CANFD_LKA_STEER_MSG.value
        if 0x110 in fingerprint[CAN.CAM]:
          ret.flags |= HyundaiFlags.CANFD_LKA_STEER_MSG_ALT.value
        # Not checked on other LKA steering cars, since the ECU sending 0x1cf can go quiet during fingerprinting
        if candidate == CAR.KIA_CARNIVAL_2025 and 0x1cf not in fingerprint[CAN.ECAN]:
          ret.flags |= HyundaiFlags.CANFD_ALT_BUTTONS.value
      else:
        # no LKA steering
        if 0x1cf not in fingerprint[CAN.ECAN]:
          ret.flags |= HyundaiFlags.CANFD_ALT_BUTTONS.value
        if not ret.flags & HyundaiFlags.CANFD_RADAR_SCC:
          ret.flags |= HyundaiFlags.CANFD_CAMERA_SCC.value
        if candidate in CCNC_CAR:
          ret.flags |= HyundaiFlags.CCNC.value

      # Some LKA steering cars have alternative messages for gear checks
      # ICE cars do not have 0x130; GEARS message on 0x40 or 0x70 instead
      if 0x130 not in fingerprint[CAN.ECAN]:
        if 0x40 not in fingerprint[CAN.ECAN]:
          ret.flags |= HyundaiFlags.CANFD_ALT_GEARS_2.value
        else:
          ret.flags |= HyundaiFlags.CANFD_ALT_GEARS.value

      cfgs = [get_safety_config(structs.CarParams.SafetyModel.hyundaiCanfd), ]
      if CAN.ECAN >= 4:
        cfgs.insert(0, get_safety_config(structs.CarParams.SafetyModel.noOutput))
      ret.safetyConfigs = cfgs

      if ret.flags & HyundaiFlags.CANFD_LKA_STEER_MSG:
        ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CANFD_LKA_STEER_MSG.value
        if ret.flags & HyundaiFlags.CANFD_LKA_STEER_MSG_ALT:
          ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CANFD_LKA_STEER_MSG_ALT.value
      if ret.flags & HyundaiFlags.CANFD_ALT_BUTTONS:
        ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CANFD_ALT_BUTTONS.value
      if ret.flags & HyundaiFlags.CANFD_CAMERA_SCC:
        ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CAMERA_SCC.value
      if ret.flags & HyundaiFlags.CCNC:
        ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CANFD_CCNC.value
      if ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING:
        ret.steerControlType = structs.CarParams.SteerControlType.angle
        ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CANFD_ANGLE_STEERING.value

    else:
      # Shared configuration for non CAN-FD cars
      ret.alphaLongitudinalAvailable = not (ret.flags & (HyundaiFlags.LEGACY | HyundaiFlags.UNSUPPORTED_LONGITUDINAL))
      # Releases leave it out, since no drive shows FrogPilot slowing one of these for a car ahead, stopping it, and pulling away
      if candidate in (CAR.GENESIS_G80, CAR.HYUNDAI_IONIQ_HEV_2022) and is_release:
        ret.alphaLongitudinalAvailable = False

      # Cars with both CAN and CAN FD messages have the car's messages on bus 1 with LKA steering
      pt_bus = 0
      if ret.flags & HyundaiFlags.CAN_CANFD_BLENDED and 0x50 in fingerprint[2]:
        ret.flags |= HyundaiFlags.CANFD_LKA_STEER_MSG.value
        pt_bus = 1

      if 0x58b in fingerprint[pt_bus]:
        ret.flags |= HyundaiFlags.HAS_BSM.value

      # Send LFA message on cars with HDA
      if 0x485 in fingerprint[2]:
        ret.flags |= HyundaiFlags.SEND_LFA.value

      # These cars use the FCA11 message for the AEB and FCW signals, all others use SCC12
      if 0x38d in fingerprint[0] or 0x38d in fingerprint[2]:
        ret.flags |= HyundaiFlags.USE_FCA.value

      if ret.flags & HyundaiFlags.LEGACY:
        # these cars require a special panda safety mode due to missing counters and checksums in the messages
        ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.hyundaiLegacy)]
      else:
        ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.hyundai, 0)]

      if ret.flags & HyundaiFlags.CAMERA_SCC:
        ret.safetyConfigs[0].safetyParam |= HyundaiSafetyFlags.CAMERA_SCC.value

      # These cars have the LFA button on the steering wheel
      if 0x391 in fingerprint[pt_bus]:
        ret.flags |= HyundaiFlags.HAS_LDA_BUTTON.value

      if ret.flags & HyundaiFlags.CAN_REFRESH_MSGS:
        ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CAN_REFRESH_MSGS.value

      if ret.flags & HyundaiFlags.CAN_CANFD_BLENDED:
        ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CAN_CANFD_BLENDED.value
        if ret.flags & HyundaiFlags.CANFD_LKA_STEER_MSG:
          ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CANFD_LKA_STEER_MSG.value

    # Common lateral control setup

    ret.centerToFront = ret.wheelbase * 0.4
    ret.steerActuatorDelay = 0.1
    ret.steerLimitTimer = 0.4
    if not (ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING):
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    if ret.flags & HyundaiFlags.ALT_LIMITS:
      ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.ALT_LIMITS.value

    if ret.flags & HyundaiFlags.ALT_LIMITS_2:
      ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.ALT_LIMITS_2.value

      # see https://github.com/commaai/opendbc/pull/1137/
      if not ret.flags & HyundaiFlags.CANFD:
        ret.dashcamOnly = is_release

    # Common longitudinal control setup

    ret.radarUnavailable = RADAR_START_ADDR not in fingerprint[1] or Bus.radar not in DBC[ret.carFingerprint]
    ret.openpilotLongitudinalControl = alpha_long and ret.alphaLongitudinalAvailable
    ret.pcmCruise = not ret.openpilotLongitudinalControl
    ret.longitudinalActuatorDelay = 0.5

    if ret.openpilotLongitudinalControl:
      ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.LONG.value
    elif candidate == CAR.GENESIS_G90 and ret.flags & HyundaiFlags.USE_FCA:
      ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.SEND_MDPS12.value
    if ret.flags & HyundaiFlags.HYBRID:
      ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.HYBRID_GAS.value
    elif ret.flags & HyundaiFlags.EV:
      ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.EV_GAS.value
    elif ret.flags & HyundaiFlags.FCEV:
      ret.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.FCEV_GAS.value

    # Car specific configuration overrides

    if candidate == CAR.KIA_OPTIMA_G4_FL:
      ret.steerActuatorDelay = 0.2

    # Dashcam cars are missing a test route, or otherwise need validation
    # TODO: Optima Hybrid 2017 uses a different SCC12 checksum
    if candidate in (CAR.KIA_OPTIMA_H,):
      ret.dashcamOnly = True

    # Releases only record on these, since no drive shows FrogPilot steering one at freeway speed
    if candidate in (CAR.GENESIS_G70_2026, CAR.GENESIS_G80_2ND_GEN, CAR.GENESIS_GV80_2025, CAR.HYUNDAI_ELANTRA_2024, CAR.HYUNDAI_ELANTRA_HEV_2024,
                     CAR.HYUNDAI_IONIQ_5_PE, CAR.HYUNDAI_IONIQ_9, CAR.HYUNDAI_KONA_2ND_GEN, CAR.HYUNDAI_KONA_HEV_2ND_GEN, CAR.HYUNDAI_PALISADE_2023,
                     CAR.HYUNDAI_SANTA_CRUZ_2025, CAR.HYUNDAI_SANTA_FE_5TH_GEN, CAR.HYUNDAI_SANTA_FE_HEV_5TH_GEN, CAR.HYUNDAI_SONATA_2024,
                     CAR.HYUNDAI_SONATA_HEV_2024, CAR.HYUNDAI_SONATA_LF_HYBRID, CAR.HYUNDAI_TUCSON_2025, CAR.HYUNDAI_TUCSON_4TH_GEN_US,
                     CAR.HYUNDAI_TUCSON_HEV_2025, CAR.HYUNDAI_TUCSON_PHEV_2025, CAR.KIA_CARNIVAL_2025, CAR.KIA_CEED_SPORTSWAGON, CAR.KIA_EV6_2025,
                     CAR.KIA_EV9, CAR.KIA_K4_2025, CAR.KIA_K5_2025, CAR.KIA_K5_HEV_2024, CAR.KIA_NIRO_PLUS_EV, CAR.KIA_SELTOS_2023,
                     CAR.KIA_SORENTO_2024) and is_release:
      ret.dashcamOnly = True

    # Of the ccNC cars steered by torque, only the Kona Electric and the 2025 Carnival are supported with HDA II (LKA steering)
    if candidate in CCNC_CAR - {CAR.HYUNDAI_KONA_EV_2ND_GEN, CAR.KIA_CARNIVAL_2025} and ret.flags & HyundaiFlags.CANFD_LKA_STEER_MSG and \
       not ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING:
      ret.dashcamOnly = True

    # LKA steering with the alt steering message hasn't been seen on these cars
    if candidate == CAR.HYUNDAI_PALISADE_2023 and 0x110 in fingerprint[2]:
      ret.dashcamOnly = True

    # Without HDA II, the other cars have the same firmware but take their steering angle in LFA_ALT, which openpilot only sends to the Santa Fe
    if ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING and not (ret.flags & (HyundaiFlags.CANFD_LKA_STEER_MSG_ALT | HyundaiFlags.CCNC)) and not docs:
      ret.dashcamOnly = True

    # FrogPilot variables
    # Only a smartMDPS sends 0x2AA
    # Releases keep the minimum, since no drive shows one steering down to a stop
    if 0x2AA in fingerprint[0] and candidate in MODIFIED_CARS:
      if not is_release:
        ret.minSteerSpeed = 0.

      ret.carFingerprint = MODIFIED_CARS[candidate]

    # Releases only record on it, since no drive shows FrogPilot steering one at freeway speed and controlling its gas and brakes to a stop
    if candidate == CAR.HYUNDAI_AZERA_DIESEL_6TH_GEN:
      ret.dashcamOnly = is_release

    return ret

  @staticmethod
  def init(CP, can_recv, can_send, communication_control=None):
    # 0x80 silences response
    if communication_control is None:
      communication_control = bytes([uds.SERVICE_TYPE.COMMUNICATION_CONTROL, 0x80 | uds.CONTROL_TYPE.DISABLE_RX_DISABLE_TX, uds.MESSAGE_TYPE.NORMAL])

    if CP.openpilotLongitudinalControl and not (CP.flags & (HyundaiFlags.CANFD_CAMERA_SCC | HyundaiFlags.CAMERA_SCC)):
      addr, bus = 0x7d0, CanBus(CP).ECAN if CP.flags & HyundaiFlags.CANFD else 0
      if CP.flags & HyundaiFlags.CANFD_LKA_STEER_MSG.value:
        addr, bus = 0x730, CanBus(CP).ECAN
      disable_ecu(can_recv, can_send, bus=bus, addr=addr, com_cont_req=communication_control)

    # for blinkers
    if CP.flags & HyundaiFlags.CANFD_ENABLE_BLINKERS:
      disable_ecu(can_recv, can_send, bus=CanBus(CP).ECAN, addr=0x7B1, com_cont_req=communication_control)

  @staticmethod
  def deinit(CP, can_recv, can_send):
    communication_control = bytes([uds.SERVICE_TYPE.COMMUNICATION_CONTROL, 0x80 | uds.CONTROL_TYPE.ENABLE_RX_ENABLE_TX, uds.MESSAGE_TYPE.NORMAL])
    CarInterface.init(CP, can_recv, can_send, communication_control)
