from cereal import car
from panda import Panda
from openpilot.common.params import Params
from openpilot.selfdrive.car.hyundai.hyundaicanfd import CanBus
from openpilot.selfdrive.car.hyundai.values import HyundaiFlags, CAR, CCNC_CAR, DBC, CANFD_CAR, CAMERA_SCC_CAR, CANFD_RADAR_SCC_CAR, \
                                         CANFD_UNSUPPORTED_LONGITUDINAL_CAR, EV_CAR, HYBRID_CAR, LEGACY_SAFETY_MODE_CAR, \
                                         MODIFIED_CARS, STOCK_CARS, UNSUPPORTED_LONGITUDINAL_CAR, Buttons
from openpilot.selfdrive.car.hyundai.radar_interface import RADAR_START_ADDR
from openpilot.selfdrive.car import create_button_events, get_safety_config
from openpilot.selfdrive.car.interfaces import CarInterfaceBase
from openpilot.selfdrive.car.disable_ecu import disable_ecu

Ecu = car.CarParams.Ecu
ButtonType = car.CarState.ButtonEvent.Type
EventName = car.CarEvent.EventName
GearShifter = car.CarState.GearShifter
ENABLE_BUTTONS = (Buttons.RES_ACCEL, Buttons.SET_DECEL, Buttons.CANCEL)
BUTTONS_DICT = {Buttons.RES_ACCEL: ButtonType.accelCruise, Buttons.SET_DECEL: ButtonType.decelCruise,
                Buttons.GAP_DIST: ButtonType.gapAdjustCruise, Buttons.CANCEL: ButtonType.cancel}


class CarInterface(CarInterfaceBase):
  @staticmethod
  def _get_params(ret, candidate, fingerprint, car_fw, experimental_long, docs):
    # FrogPilot variables
    candidate = STOCK_CARS.get(candidate, candidate)

    ret.carName = "hyundai"
    ret.radarUnavailable = RADAR_START_ADDR not in fingerprint[1] or DBC[ret.carFingerprint]["radar"] is None

    # These cars have been put into dashcam only due to both a lack of users and test coverage.
    # These cars likely still work fine. Once a user confirms each car works and a test route is
    # added to selfdrive/car/tests/routes.py, we can remove it from this list.
    # FIXME: the Optima Hybrid 2017 uses a different SCC12 checksum
    ret.dashcamOnly = candidate in {CAR.KIA_OPTIMA_H, }

    # Releases only record on these, since no drive shows FrogPilot steering one at freeway speed
    if candidate in (CAR.GENESIS_G70_2026, CAR.GENESIS_G80_2ND_GEN, CAR.GENESIS_GV80_2025, CAR.HYUNDAI_ELANTRA_2024, CAR.HYUNDAI_ELANTRA_HEV_2024,
                     CAR.HYUNDAI_IONIQ_5_PE, CAR.HYUNDAI_IONIQ_9, CAR.HYUNDAI_KONA_2ND_GEN, CAR.HYUNDAI_KONA_HEV_2ND_GEN, CAR.HYUNDAI_PALISADE_2023,
                     CAR.HYUNDAI_SANTA_CRUZ_2025, CAR.HYUNDAI_SANTA_FE_5TH_GEN, CAR.HYUNDAI_SANTA_FE_HEV_5TH_GEN, CAR.HYUNDAI_SONATA_2024,
                     CAR.HYUNDAI_SONATA_HEV_2024, CAR.HYUNDAI_SONATA_LF_HYBRID, CAR.HYUNDAI_TUCSON_2025, CAR.HYUNDAI_TUCSON_4TH_GEN_US,
                     CAR.HYUNDAI_TUCSON_HEV_2025, CAR.HYUNDAI_TUCSON_PHEV_2025, CAR.KIA_CARNIVAL_2025, CAR.KIA_CEED_SPORTSWAGON, CAR.KIA_EV6_2025, CAR.KIA_EV9,
                     CAR.KIA_K4_2025, CAR.KIA_K5_2025, CAR.KIA_K5_HEV_2024, CAR.KIA_NIRO_PLUS_EV, CAR.KIA_SELTOS_2023, CAR.KIA_SORENTO_2024):
      ret.dashcamOnly = docs or Params().get_bool("IsReleaseBranch")

    cam_can = CanBus(None, fingerprint).CAM
    hda2 = Ecu.adas in [fw.ecu for fw in car_fw] or 0x50 in fingerprint[cam_can] or 0x110 in fingerprint[cam_can]
    CAN = CanBus(None, fingerprint, hda2)

    if candidate in CANFD_CAR:
      # Check if the car is hybrid. Only HEV/PHEV cars have 0xFA on E-CAN.
      if 0xFA in fingerprint[CAN.ECAN]:
        ret.flags |= HyundaiFlags.HYBRID.value
      elif candidate in EV_CAR:
        ret.flags |= HyundaiFlags.EV.value

      # detect HDA2 with ADAS Driving ECU
      if hda2:
        ret.flags |= HyundaiFlags.CANFD_HDA2.value
        if 0x110 in fingerprint[CAN.CAM]:
          ret.flags |= HyundaiFlags.CANFD_HDA2_ALT_STEERING.value
        # Not checked on other HDA2 cars, since the ECU sending 0x1cf can go quiet during fingerprinting
        if candidate == CAR.KIA_CARNIVAL_2025 and 0x1cf not in fingerprint[CAN.ECAN]:
          ret.flags |= HyundaiFlags.CANFD_ALT_BUTTONS.value
      else:
        # non-HDA2
        if 0x1cf not in fingerprint[CAN.ECAN]:
          ret.flags |= HyundaiFlags.CANFD_ALT_BUTTONS.value
        if candidate not in CANFD_RADAR_SCC_CAR:
          ret.flags |= HyundaiFlags.CANFD_CAMERA_SCC.value
        if candidate in CCNC_CAR:
          ret.flags |= HyundaiFlags.CCNC.value

      # Some HDA2 cars have alternative messages for gear checks
      # ICE cars do not have 0x130; GEARS message on 0x40 or 0x70 instead
      if 0x130 not in fingerprint[CAN.ECAN]:
        if 0x40 not in fingerprint[CAN.ECAN]:
          ret.flags |= HyundaiFlags.CANFD_ALT_GEARS_2.value
        else:
          ret.flags |= HyundaiFlags.CANFD_ALT_GEARS.value
    else:
      # TODO: detect EV and hybrid
      if candidate in HYBRID_CAR:
        ret.flags |= HyundaiFlags.HYBRID.value
      elif candidate in EV_CAR:
        ret.flags |= HyundaiFlags.EV.value

      # Cars with both CAN and CAN FD messages have the car's messages on bus 1 with HDA2
      hda2 = bool(ret.flags & HyundaiFlags.CAN_CANFD_BLENDED) and 0x50 in fingerprint[cam_can]
      if hda2:
        ret.flags |= HyundaiFlags.CANFD_HDA2.value
      CAN = CanBus(None, fingerprint, hda2)

      # Send LFA message on cars with HDA
      if 0x485 in fingerprint[CAN.CAM]:
        ret.flags |= HyundaiFlags.SEND_LFA.value

      # These cars use the FCA11 message for the AEB and FCW signals, all others use SCC12
      if 0x38d in fingerprint[0] or 0x38d in fingerprint[2]:
        ret.flags |= HyundaiFlags.USE_FCA.value

    ret.steerActuatorDelay = 0.1  # Default delay
    ret.steerLimitTimer = 0.4
    if not (ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING):
      CarInterfaceBase.configure_torque_tune(candidate, ret.lateralTuning)

    if candidate == CAR.KIA_OPTIMA_G4_FL:
      ret.steerActuatorDelay = 0.2

    # *** longitudinal control ***
    if candidate in CANFD_CAR:
      # longitudinal disables the ADAS ECU, which turns our angle into the MDPS's command
      ret.experimentalLongitudinalAvailable = candidate not in CANFD_UNSUPPORTED_LONGITUDINAL_CAR and not (ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING)
      if hda2 and (Ecu.adas not in [fw.ecu for fw in car_fw] or candidate in CANFD_RADAR_SCC_CAR):
        # this needs to be figured out for cars without an ADAS ECU, and isn't proven on the radar SCC platforms
        ret.experimentalLongitudinalAvailable = False
    else:
      ret.experimentalLongitudinalAvailable = candidate not in UNSUPPORTED_LONGITUDINAL_CAR
      # Releases leave it out, since no drive shows FrogPilot slowing one of these for a car ahead, stopping it, and pulling away
      if candidate in (CAR.GENESIS_G80, CAR.HYUNDAI_IONIQ_HEV_2022) and (docs or Params().get_bool("IsReleaseBranch")):
        ret.experimentalLongitudinalAvailable = False
    ret.openpilotLongitudinalControl = experimental_long and ret.experimentalLongitudinalAvailable
    ret.pcmCruise = not ret.openpilotLongitudinalControl

    ret.longitudinalActuatorDelay = 0.5

    # *** feature detection ***
    if candidate in CANFD_CAR:
      ret.enableBsm = 0x1ba in fingerprint[CAN.ECAN]
    else:
      ret.enableBsm = 0x58b in fingerprint[CAN.ECAN]

    # *** panda safety config ***
    if candidate in CANFD_CAR:
      cfgs = [get_safety_config(car.CarParams.SafetyModel.hyundaiCanfd), ]
      if CAN.ECAN >= 4:
        cfgs.insert(0, get_safety_config(car.CarParams.SafetyModel.noOutput))
      ret.safetyConfigs = cfgs

      if ret.flags & HyundaiFlags.CANFD_HDA2:
        ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CANFD_HDA2
        if ret.flags & HyundaiFlags.CANFD_HDA2_ALT_STEERING:
          ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CANFD_HDA2_ALT_STEERING
      if ret.flags & HyundaiFlags.CANFD_ALT_BUTTONS:
        ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS
      if ret.flags & HyundaiFlags.CANFD_CAMERA_SCC:
        ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CAMERA_SCC
      if ret.flags & HyundaiFlags.CCNC:
        ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CANFD_CCNC
      if ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING:
        ret.steerControlType = car.CarParams.SteerControlType.angle
        ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CANFD_ANGLE_STEERING
    else:
      if candidate in LEGACY_SAFETY_MODE_CAR:
        # these cars require a special panda safety mode due to missing counters and checksums in the messages
        ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.hyundaiLegacy)]
      else:
        ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.hyundai, 0)]

      if candidate in CAMERA_SCC_CAR:
        ret.safetyConfigs[0].safetyParam |= Panda.FLAG_HYUNDAI_CAMERA_SCC

      if ret.flags & HyundaiFlags.CAN_REFRESH_MSGS:
        ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CAN_REFRESH_MSGS

      if ret.flags & HyundaiFlags.CAN_CANFD_BLENDED:
        if CAN.ECAN >= 4:
          ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.noOutput), get_safety_config(car.CarParams.SafetyModel.hyundai)]

        ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CAN_CANFD_BLENDED
        if ret.flags & HyundaiFlags.CANFD_HDA2:
          ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_CANFD_HDA2

    if ret.openpilotLongitudinalControl:
      ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_LONG
    elif candidate == CAR.GENESIS_G90 and ret.flags & HyundaiFlags.USE_FCA:
      ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_SEND_MDPS12
    if ret.flags & HyundaiFlags.HYBRID:
      ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_HYBRID_GAS
    elif ret.flags & HyundaiFlags.EV:
      ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_EV_GAS
    elif ret.flags & HyundaiFlags.FCEV:
      ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_FCEV_GAS

    if candidate in (CAR.HYUNDAI_KONA, CAR.HYUNDAI_KONA_EV, CAR.HYUNDAI_KONA_HEV, CAR.HYUNDAI_KONA_EV_2022, CAR.HYUNDAI_PALISADE_2023):
      ret.flags |= HyundaiFlags.ALT_LIMITS.value
      ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_ALT_LIMITS

    if ret.flags & HyundaiFlags.ALT_LIMITS_2:
      ret.safetyConfigs[-1].safetyParam |= Panda.FLAG_HYUNDAI_ALT_LIMITS_2

    ret.centerToFront = ret.wheelbase * 0.4

    # Of the ccNC cars steered by torque, only the Kona Electric and the 2025 Carnival are supported with HDA II
    if candidate in CCNC_CAR - {CAR.HYUNDAI_KONA_EV_2ND_GEN, CAR.KIA_CARNIVAL_2025} and ret.flags & HyundaiFlags.CANFD_HDA2 and \
       not ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING:
      ret.dashcamOnly = True

    # HDA2 with the alt steering message hasn't been seen on these cars
    if candidate == CAR.HYUNDAI_PALISADE_2023 and 0x110 in fingerprint[cam_can]:
      ret.dashcamOnly = True

    # Without HDA II, the other cars have the same firmware but take their steering angle in LFA_ALT, which openpilot only sends to the Santa Fe
    if ret.flags & HyundaiFlags.CANFD_ANGLE_STEERING and not (ret.flags & (HyundaiFlags.CANFD_HDA2_ALT_STEERING | HyundaiFlags.CCNC)) and not docs:
      ret.dashcamOnly = True

    # FrogPilot variables
    # Only a smartMDPS sends 0x2AA
    # Releases keep the minimum, since no drive shows one steering down to a stop
    if 0x2AA in fingerprint[0] and candidate in MODIFIED_CARS:
      if not Params().get_bool("IsReleaseBranch"):
        ret.minSteerSpeed = 0.

      ret.carFingerprint = MODIFIED_CARS[candidate]

    # Releases only record on it, since no drive shows FrogPilot steering one at freeway speed and controlling its gas and brakes to a stop
    if candidate == CAR.HYUNDAI_AZERA_DIESEL_6TH_GEN:
      ret.dashcamOnly = docs or Params().get_bool("IsReleaseBranch")

    return ret

  @staticmethod
  def init(CP, logcan, sendcan):
    if CP.openpilotLongitudinalControl and not (CP.flags & (HyundaiFlags.CANFD_CAMERA_SCC | HyundaiFlags.CAMERA_SCC)):
      addr, bus = 0x7d0, CanBus(CP).ECAN if CP.flags & HyundaiFlags.CANFD else 0
      if CP.flags & HyundaiFlags.CANFD_HDA2.value:
        addr, bus = 0x730, CanBus(CP).ECAN
      disable_ecu(logcan, sendcan, bus=bus, addr=addr, com_cont_req=b'\x28\x83\x01')

    # for blinkers
    if CP.flags & HyundaiFlags.ENABLE_BLINKERS:
      disable_ecu(logcan, sendcan, bus=CanBus(CP).ECAN, addr=0x7B1, com_cont_req=b'\x28\x83\x01')

  def _update(self, c):
    ret = self.CS.update(self.cp, self.cp_cam)

    if self.CS.CP.openpilotLongitudinalControl:
      ret.buttonEvents = create_button_events(self.CS.cruise_buttons[-1], self.CS.prev_cruise_buttons, BUTTONS_DICT)

    # On some newer model years, the CANCEL button acts as a pause/resume button based on the PCM state
    # To avoid re-engaging when openpilot cancels, check user engagement intention via buttons
    # Main button also can trigger an engagement on these cars
    allow_enable = any(btn in ENABLE_BUTTONS for btn in self.CS.cruise_buttons) or any(self.CS.main_buttons)
    events = self.create_common_events(ret, extra_gears=(GearShifter.sport, GearShifter.manumatic),
                                       pcm_enable=self.CS.CP.pcmCruise, allow_enable=allow_enable)

    # low speed steer alert hysteresis logic (only for cars with steer cut off above 10 m/s)
    if ret.vEgo < (self.CP.minSteerSpeed + 2.) and self.CP.minSteerSpeed > 10.:
      self.low_speed_alert = True
    if ret.vEgo > (self.CP.minSteerSpeed + 4.):
      self.low_speed_alert = False
    if self.low_speed_alert:
      events.add(car.CarEvent.EventName.belowSteerSpeed)

    ret.events = events.to_msg()

    return ret
