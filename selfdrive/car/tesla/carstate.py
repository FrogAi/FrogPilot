import copy
from cereal import car
from openpilot.common.conversions import Conversions as CV
from opendbc.can.can_define import CANDefine
from opendbc.can.parser import CANParser
from openpilot.selfdrive.car import create_button_events
from openpilot.selfdrive.car.interfaces import CarStateBase
from openpilot.selfdrive.car.tesla.values import DBC, CANBUS, GEAR_MAP, STEER_THRESHOLD, TeslaFlags

ButtonType = car.CarState.ButtonEvent.Type

HW1_DOORS = ("BOOT_STATE", "DOOR_STATE_FL", "DOOR_STATE_FR", "DOOR_STATE_FrontTrunk", "DOOR_STATE_RL", "DOOR_STATE_RR")


class CarState(CarStateBase):
  def __init__(self, CP):
    super().__init__(CP)
    self.can_define = CANDefine(DBC[CP.carFingerprint]['pt'])

    self.autopark = False
    self.autopark_prev = False
    self.cruise_enabled_prev = False

    self.hands_on_level = 0
    self.das_control = None

    self.acc_cancel_prev = False
    self.cancel_prev = False
    self.cruise_frames = 0
    self.scroll_frames = 0

  def update_autopark_state(self, autopark_state: str, cruise_enabled: bool):
    autopark_now = autopark_state in ("ACTIVE", "COMPLETE", "SELFPARK_STARTED",
                                      # HW1, until the camera has left every parking state
                                      "APC_ABORT", "APC_BACKWARD", "APC_COMPLETE", "APC_FORWARD", "APC_PAUSE", "APC_SELFPARK_START", "APC_UNPARK_COMPLETE")
    if autopark_now and not self.autopark_prev and not self.cruise_enabled_prev:
      self.autopark = True
    if not autopark_now:
      self.autopark = False
    self.autopark_prev = autopark_now
    self.cruise_enabled_prev = cruise_enabled

  def update(self, cp, cp_cam):
    if self.CP.flags & TeslaFlags.HW1:
      return self.update_hw1(cp, cp_cam)

    ret = car.CarState.new_message()

    # Vehicle speed
    ret.vEgoRaw = cp.vl["DI_speed"]["DI_vehicleSpeed"] * CV.KPH_TO_MS
    ret.vEgo, ret.aEgo = self.update_speed_kf(ret.vEgoRaw)

    # Speed on the car's own screen, 255 when it has none to show
    ui_speed = cp.vl["DI_speed"]["DI_uiSpeed"]
    ui_speed_units = self.can_define.dv["DI_speed"]["DI_uiSpeedUnits"].get(int(cp.vl["DI_speed"]["DI_uiSpeedUnits"]), None)
    if ui_speed == 255:
      ret.vEgoCluster = ret.vEgo
    elif ui_speed_units == "DI_SPEED_KPH":
      ret.vEgoCluster = ui_speed * CV.KPH_TO_MS
    elif ui_speed_units == "DI_SPEED_MPH":
      ret.vEgoCluster = ui_speed * CV.MPH_TO_MS

    # Gas pedal
    ret.gasPressed = cp.vl["DI_systemStatus"]["DI_accelPedalPos"] > 0

    # Brake pedal
    ret.brakePressed = cp.vl["ESP_status"]["ESP_driverBrakeApply"] == 2

    # Steering wheel
    epas_status = cp.vl["EPAS3S_sysStatus"]
    self.hands_on_level = epas_status["EPAS3S_handsOnLevel"]
    ret.steeringAngleDeg = -epas_status["EPAS3S_internalSAS"]
    ret.steeringRateDeg = -cp_cam.vl["SCCM_steeringAngleSensor"]["SCCM_steeringAngleSpeed"]
    ret.steeringTorque = -epas_status["EPAS3S_torsionBarTorque"]

    # stock handsOnLevel uses >0.5 for 0.25s, but is too slow
    ret.steeringPressed = self.update_steering_pressed(abs(ret.steeringTorque) > STEER_THRESHOLD, 5)

    eac_status = self.can_define.dv["EPAS3S_sysStatus"]["EPAS3S_eacStatus"].get(int(epas_status["EPAS3S_eacStatus"]), None)
    ret.steerFaultPermanent = eac_status == "EAC_FAULT"
    ret.steerFaultTemporary = eac_status == "EAC_INHIBITED"

    # FSD disengages using union of handsOnLevel (slow overrides) and high angle rate faults (fast overrides, high speed)
    eac_error_code = self.can_define.dv["EPAS3S_sysStatus"]["EPAS3S_eacErrorCode"].get(int(epas_status["EPAS3S_eacErrorCode"]), None)
    ret.steeringDisengage = self.hands_on_level >= 3 or (eac_status == "EAC_INHIBITED" and
                                                         eac_error_code == "EAC_ERROR_HIGH_ANGLE_RATE_SAFETY")

    # Cruise state
    cruise_state = self.can_define.dv["DI_state"]["DI_cruiseState"].get(int(cp.vl["DI_state"]["DI_cruiseState"]), None)
    speed_units = self.can_define.dv["DI_state"]["DI_speedUnits"].get(int(cp.vl["DI_state"]["DI_speedUnits"]), None)

    autopark_state = self.can_define.dv["DI_state"]["DI_autoparkState"].get(int(cp.vl["DI_state"]["DI_autoparkState"]), None)
    cruise_enabled = cruise_state in ("ENABLED", "STANDSTILL", "OVERRIDE", "PRE_FAULT", "PRE_CANCEL")
    self.update_autopark_state(autopark_state, cruise_enabled)

    # Match panda safety cruise engaged logic
    ret.cruiseState.enabled = cruise_enabled and not self.autopark
    if speed_units == "KPH":
      ret.cruiseState.speed = max(cp.vl["DI_state"]["DI_digitalSpeed"] * CV.KPH_TO_MS, 1e-3)
    elif speed_units == "MPH":
      ret.cruiseState.speed = max(cp.vl["DI_state"]["DI_digitalSpeed"] * CV.MPH_TO_MS, 1e-3)
    ret.cruiseState.available = cruise_state == "STANDBY" or ret.cruiseState.enabled
    ret.cruiseState.standstill = False  # This needs to be false, since we can resume from stop without sending anything special
    ret.standstill = cp.vl["ESP_B"]["ESP_vehicleStandstillSts"] == 1
    ret.accFaulted = cruise_state == "FAULT"

    # Gear
    ret.gearShifter = GEAR_MAP[self.can_define.dv["DI_systemStatus"]["DI_gear"].get(int(cp.vl["DI_systemStatus"]["DI_gear"]), "DI_GEAR_INVALID")]

    # Doors
    ret.doorOpen = cp.vl["UI_warning"]["anyDoorOpen"] == 1

    # Blinkers
    ret.leftBlinker = cp.vl["UI_warning"]["leftBlinkerBlinking"] in (1, 2)
    ret.rightBlinker = cp.vl["UI_warning"]["rightBlinkerBlinking"] in (1, 2)

    # Seatbelt
    ret.seatbeltUnlatched = cp.vl["UI_warning"]["buckleStatus"] != 1

    # Blindspot
    ret.leftBlindspot = cp_cam.vl["DAS_status"]["DAS_blindSpotRearLeft"] != 0
    ret.rightBlindspot = cp_cam.vl["DAS_status"]["DAS_blindSpotRearRight"] != 0

    # AEB
    ret.stockAeb = cp_cam.vl["DAS_control"]["DAS_aebEvent"] == 1

    # LKAS
    ret.stockLkas = cp_cam.vl["DAS_steeringControl"]["DAS_steeringControlType"] == 2  # LANE_KEEP_ASSIST

    # Stock Autosteer should be off (includes FSD)
    # TODO: find for HW2.5 vehicles
    if not (self.CP.flags & TeslaFlags.MISSING_DAS_SETTINGS):
      ret.invalidLkasSetting = cp_cam.vl["DAS_settings"]["DAS_autosteerEnabled"] != 0

    # Buttons # ToDo: add Gap adjust button
    # Cars with no stalk cancel with the scroll wheel, which only shows as the stock cruise asking to cancel. It asks at other times too, so
    # count it only within 1 s of a press and not in the first 0.5 s after turning on, both from comma's logs in opendbc#3203
    self.cruise_frames = self.cruise_frames + 1 if cruise_enabled else 0
    self.scroll_frames = 100 if cp.vl["UI_warning"]["scrollWheelPressed"] else max(self.scroll_frames - 1, 0)
    acc_cancel = cp_cam.vl["DAS_control"]["DAS_accState"] == 13  # ACC_CANCEL_GENERIC_SILENT
    cancel = self.CP.openpilotLongitudinalControl and acc_cancel and not self.acc_cancel_prev and self.scroll_frames > 0 and self.cruise_frames > 50
    ret.buttonEvents = create_button_events(cancel, self.cancel_prev, {1: ButtonType.cancel})
    self.acc_cancel_prev = acc_cancel
    self.cancel_prev = cancel

    # Messages needed by carcontroller
    self.das_control = copy.copy(cp_cam.vl["DAS_control"])

    return ret

  def update_hw1(self, cp, cp_cam):
    ret = car.CarState.new_message()

    # Vehicle speed, negative in reverse
    ret.vEgoRaw = abs(cp.vl["DI_torque2"]["DI_vehicleSpeed"]) * CV.MPH_TO_MS
    ret.vEgo, ret.aEgo = self.update_speed_kf(ret.vEgoRaw)

    # Gas pedal
    ret.gasPressed = cp.vl["DI_torque1"]["DI_pedalPos"] > 0

    # Brake pedal, DI_torque2's DI_brakePedal is also set when the car brakes for openpilot
    ret.brakePressed = cp.vl["BrakeMessage"]["driverBrakeStatus"] == 2

    # Steering wheel
    epas_status = cp.vl["EPAS_sysStatus"]
    self.hands_on_level = epas_status["EPAS_handsOnLevel"]
    ret.steeringAngleDeg = -epas_status["EPAS_internalSAS"]
    ret.steeringRateDeg = -cp.vl["STW_ANGLHP_STAT"]["StW_AnglHP_Spd"]
    ret.steeringTorque = -epas_status["EPAS_torsionBarTorque"]

    # stock handsOnLevel uses >0.5 for 0.25s, but is too slow
    ret.steeringPressed = self.update_steering_pressed(abs(ret.steeringTorque) > STEER_THRESHOLD, 5)

    eac_status = self.can_define.dv["EPAS_sysStatus"]["EPAS_eacStatus"].get(int(epas_status["EPAS_eacStatus"]), None)
    ret.steerFaultPermanent = eac_status == "EAC_FAULT"
    ret.steerFaultTemporary = eac_status == "EAC_INHIBITED"

    eac_error_code = self.can_define.dv["EPAS_sysStatus"]["EPAS_eacErrorCode"].get(int(epas_status["EPAS_eacErrorCode"]), None)
    ret.steeringDisengage = self.hands_on_level >= 3 or (eac_status == "EAC_INHIBITED" and
                                                         eac_error_code == "EAC_ERROR_HIGH_ANGLE_RATE_SAFETY")

    # Cruise state
    cruise_state = self.can_define.dv["DI_state"]["DI_cruiseState"].get(int(cp.vl["DI_state"]["DI_cruiseState"]), None)
    speed_units = self.can_define.dv["DI_state"]["DI_speedUnits"].get(int(cp.vl["DI_state"]["DI_speedUnits"]), None)

    # The camera commands Autopark/Summon
    acc_state = self.can_define.dv["DAS_control"]["DAS_accState"].get(int(cp_cam.vl["DAS_control"]["DAS_accState"]), None)
    cruise_enabled = cruise_state in ("ENABLED", "STANDSTILL", "OVERRIDE", "PRE_FAULT", "PRE_CANCEL")
    self.update_autopark_state(acc_state, cruise_enabled)

    # Match panda safety cruise engaged logic
    ret.cruiseState.enabled = cruise_enabled and not self.autopark
    if speed_units == "KPH":
      ret.cruiseState.speed = max(cp.vl["DI_state"]["DI_digitalSpeed"] * CV.KPH_TO_MS, 1e-3)
    elif speed_units == "MPH":
      ret.cruiseState.speed = max(cp.vl["DI_state"]["DI_digitalSpeed"] * CV.MPH_TO_MS, 1e-3)
    ret.cruiseState.available = cruise_state == "STANDBY" or ret.cruiseState.enabled
    ret.cruiseState.standstill = False  # This needs to be false, since we can resume from stop without sending anything special
    ret.standstill = ret.vEgoRaw == 0
    ret.accFaulted = cruise_state == "FAULT"

    # Gear
    ret.gearShifter = GEAR_MAP[self.can_define.dv["DI_torque2"]["DI_gear"].get(int(cp.vl["DI_torque2"]["DI_gear"]), "DI_GEAR_INVALID")]

    # Doors
    ret.doorOpen = any(cp.vl["GTW_carState"][door] == 1 for door in HW1_DOORS)

    # Blinkers
    ret.leftBlinker = cp.vl["GTW_carState"]["BC_indicatorLStatus"] == 1
    ret.rightBlinker = cp.vl["GTW_carState"]["BC_indicatorRStatus"] == 1

    # Seatbelt
    if self.CP.flags & TeslaFlags.NO_SDM1:
      ret.seatbeltUnlatched = cp.vl["RCM_status"]["RCM_buckleDriverStatus"] != 1
    else:
      ret.seatbeltUnlatched = cp.vl["SDM1"]["SDM_bcklDrivStatus"] != 1

    # AEB
    ret.stockAeb = cp_cam.vl["DAS_control"]["DAS_aebEvent"] == 1

    # LKAS
    ret.stockLkas = cp_cam.vl["DAS_steeringControl"]["DAS_steeringControlType"] == 2

    # Stock Autosteer should be off
    ret.invalidLkasSetting = cp.vl["MCU_chassisControl"]["MCU_latControlEnable"] != 0

    # Messages needed by carcontroller
    self.das_control = copy.copy(cp_cam.vl["DAS_control"])

    return ret

  @staticmethod
  def get_can_parser(CP):
    if CP.flags & TeslaFlags.HW1:
      messages = [
        # sig_address, frequency
        ("BrakeMessage", 50),
        ("DI_state", 10),
        ("DI_torque1", 100),
        ("DI_torque2", 100),
        ("EPAS_sysStatus", 25),
        ("GTW_carState", 10),
        ("MCU_chassisControl", 2),  # 2 Hz, with more frames when a setting changes on the touchscreen
        ("STW_ANGLHP_STAT", 100),
      ]

      if CP.flags & TeslaFlags.NO_SDM1:
        messages.append(("RCM_status", 1))
      else:
        messages.append(("SDM1", 10))

      return CANParser(DBC[CP.carFingerprint]['pt'], messages, CANBUS.party)

    messages = [
      # sig_address, frequency
      ("DI_speed", 50),
      ("ESP_B", 50),
      ("DI_systemStatus", 100),
      ("ESP_status", 50),
      ("DI_state", 10),
      ("EPAS3S_sysStatus", 100),
      ("UI_warning", 10)
    ]

    return CANParser(DBC[CP.carFingerprint]['pt'], messages, CANBUS.party)

  @staticmethod
  def get_cam_can_parser(CP):
    if CP.flags & TeslaFlags.HW1:
      messages = [
        ("DAS_control", 25),
        ("DAS_steeringControl", 50),
      ]

      return CANParser(DBC[CP.carFingerprint]['pt'], messages, CANBUS.autopilot_party)

    messages = [
      ("DAS_control", 25),
      ("DAS_steeringControl", 50),
      ("DAS_status", 2),
      ("SCCM_steeringAngleSensor", 100),
    ]

    if not (CP.flags & TeslaFlags.MISSING_DAS_SETTINGS):
      messages.append(("DAS_settings", 2))

    return CANParser(DBC[CP.carFingerprint]['pt'], messages, CANBUS.autopilot_party)
