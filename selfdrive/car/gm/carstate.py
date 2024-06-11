import copy
from cereal import car
from collections import deque
from openpilot.common.conversions import Conversions as CV
from openpilot.common.numpy_fast import mean
from opendbc.can.can_define import CANDefine
from opendbc.can.parser import CANParser
from openpilot.selfdrive.car.interfaces import CarStateBase
from openpilot.selfdrive.car.gm.values import ALT_ACCS, ASCM_INT, CAR, CC_ONLY_CAR, DBC, DISTANCE_MENU_CAR, SDGM_CAR, AccState, CanBus, GMFlags, \
                                              STEER_THRESHOLD

from openpilot.frogpilot.selfdrive.car.tunes import frogpilot_gm_tune

TransmissionType = car.CarParams.TransmissionType
NetworkLocation = car.CarParams.NetworkLocation
STANDSTILL_THRESHOLD = 10 * 0.0311 * CV.KPH_TO_MS


class CarState(CarStateBase):
  def __init__(self, CP):
    super().__init__(CP)
    can_define = CANDefine(DBC[CP.carFingerprint]["pt"])
    self.shifter_values = can_define.dv["ECMPRDNL2"]["PRNDL2"]
    self.cluster_speed_hyst_gap = CV.KPH_TO_MS / 2.
    self.cluster_min_speed = CV.KPH_TO_MS / 2.

    self.loopback_lka_steering_cmd_updated = False
    self.loopback_lka_steering_cmd_ts_nanos = 0
    self.pt_lka_steering_cmd_counter = 0
    self.cam_lka_steering_cmd_counter = 0
    self.buttons_counter = 0

    self.prev_distance_button = 0
    self.distance_button = 0

    # OPGM variables
    self.button_msgs = deque(maxlen=4)

  def update(self, pt_cp, cam_cp, loopback_cp):
    ret = car.CarState.new_message()

    self.prev_cruise_buttons = self.cruise_buttons
    self.prev_distance_button = self.distance_button
    self.cruise_buttons = pt_cp.vl["ASCMSteeringButton"]["ACCButtons"]
    self.distance_button = pt_cp.vl["ASCMSteeringButton"]["DistanceButton"]
    self.buttons_counter = pt_cp.vl["ASCMSteeringButton"]["RollingCounter"]
    self.pscm_status = copy.copy(pt_cp.vl["PSCMStatus"])
    # This is to avoid a fault where you engage while still moving backwards after shifting to D.
    # An Equinox has been seen with an unsupported status (3), so only check if either wheel is in reverse (2)
    self.moving_backward = (pt_cp.vl["EBCMWheelSpdRear"]["RLWheelDir"] == 2) or (pt_cp.vl["EBCMWheelSpdRear"]["RRWheelDir"] == 2)

    # Variables used for avoiding LKAS faults
    self.loopback_lka_steering_cmd_updated = len(loopback_cp.vl_all["ASCMLKASteeringCmd"]["RollingCounter"]) > 0
    if self.loopback_lka_steering_cmd_updated:
      self.loopback_lka_steering_cmd_ts_nanos = loopback_cp.ts_nanos["ASCMLKASteeringCmd"]["RollingCounter"]
    if self.CP.networkLocation == NetworkLocation.fwdCamera:
      self.pt_lka_steering_cmd_counter = pt_cp.vl["ASCMLKASteeringCmd"]["RollingCounter"]

      # OPGM variables
      if not self.CP.flags & GMFlags.NO_CAMERA:
        self.cam_lka_steering_cmd_counter = cam_cp.vl["ASCMLKASteeringCmd"]["RollingCounter"]

    left_whl_sign = -1 if pt_cp.vl["EBCMWheelSpdRear"]["RLWheelDir"] == 2 else 1
    right_whl_sign = -1 if pt_cp.vl["EBCMWheelSpdRear"]["RRWheelDir"] == 2 else 1
    ret.wheelSpeeds = self.get_wheel_speeds(
      left_whl_sign * pt_cp.vl["EBCMWheelSpdFront"]["FLWheelSpd"],
      right_whl_sign * pt_cp.vl["EBCMWheelSpdFront"]["FRWheelSpd"],
      left_whl_sign * pt_cp.vl["EBCMWheelSpdRear"]["RLWheelSpd"],
      right_whl_sign * pt_cp.vl["EBCMWheelSpdRear"]["RRWheelSpd"],
    )
    ret.vEgoRaw = mean([ret.wheelSpeeds.fl, ret.wheelSpeeds.fr, ret.wheelSpeeds.rl, ret.wheelSpeeds.rr])
    ret.vEgo, ret.aEgo = self.update_speed_kf(ret.vEgoRaw)
    # sample rear wheel speeds, standstill=True if ECM allows engagement with brake
    ret.standstill = abs(ret.wheelSpeeds.rl) <= STANDSTILL_THRESHOLD and abs(ret.wheelSpeeds.rr) <= STANDSTILL_THRESHOLD

    if pt_cp.vl["ECMPRDNL2"]["ManualMode"] == 1:
      ret.gearShifter = self.parse_gear_shifter("T")
    else:
      ret.gearShifter = self.parse_gear_shifter(self.shifter_values.get(pt_cp.vl["ECMPRDNL2"]["PRNDL2"], None))

    ret.brake = pt_cp.vl["ECMAcceleratorPos"]["BrakePedalPos"]
    if self.CP.networkLocation == NetworkLocation.fwdCamera:
      ret.brakePressed = pt_cp.vl["ECMEngineStatus"]["BrakePressed"] != 0
    else:
      # Some Volt 2016-17 have loose brake pedal push rod retainers which causes the ECM to believe
      # that the brake is being intermittently pressed without user interaction.
      # To avoid a cruise fault we need to use a conservative brake position threshold
      # https://static.nhtsa.gov/odi/tsbs/2017/MC-10137629-9999.pdf
      ret.brakePressed = pt_cp.vl["ECMAcceleratorPos"]["BrakePedalPos"] >= 8

    # Regen braking is braking
    if self.CP.transmissionType == TransmissionType.direct:
      ret.regenBraking = pt_cp.vl["EBCMRegenPaddle"]["RegenPaddle"] != 0

    ret.gas = pt_cp.vl["AcceleratorPedal2"]["AcceleratorPedal2"] / 254.
    ret.gasPressed = ret.gas > 1e-5

    ret.steeringAngleDeg = pt_cp.vl["PSCMSteeringAngle"]["SteeringWheelAngle"]
    ret.steeringRateDeg = pt_cp.vl["PSCMSteeringAngle"]["SteeringWheelRate"]
    ret.steeringTorque = pt_cp.vl["PSCMStatus"]["LKADriverAppldTrq"]
    ret.steeringTorqueEps = pt_cp.vl["PSCMStatus"]["LKATorqueDelivered"]
    ret.steeringPressed = abs(ret.steeringTorque) > STEER_THRESHOLD

    # 0 inactive, 1 active, 2 temporarily limited, 3 failed
    self.lkas_status = pt_cp.vl["PSCMStatus"]["LKATorqueDeliveredStatus"]
    ret.steerFaultTemporary = self.lkas_status == 2
    ret.steerFaultPermanent = self.lkas_status == 3

    # 1 - open, 0 - closed
    ret.doorOpen = (pt_cp.vl["BCMDoorBeltStatus"]["FrontLeftDoor"] == 1 or
                    pt_cp.vl["BCMDoorBeltStatus"]["FrontRightDoor"] == 1 or
                    pt_cp.vl["BCMDoorBeltStatus"]["RearLeftDoor"] == 1 or
                    pt_cp.vl["BCMDoorBeltStatus"]["RearRightDoor"] == 1)

    # 1 - latched
    ret.seatbeltUnlatched = pt_cp.vl["BCMDoorBeltStatus"]["LeftSeatBelt"] == 0
    ret.leftBlinker = pt_cp.vl["BCMTurnSignals"]["TurnSignals"] == 1
    ret.rightBlinker = pt_cp.vl["BCMTurnSignals"]["TurnSignals"] == 2

    ret.parkingBrake = pt_cp.vl["BCMGeneralPlatformStatus"]["ParkBrakeSwActive"] == 1
    ret.cruiseState.available = pt_cp.vl["ECMEngineStatus"]["CruiseMainOn"] != 0
    ret.espDisabled = pt_cp.vl["ESPStatus"]["TractionControlOn"] != 1
    ret.accFaulted = (pt_cp.vl["AcceleratorPedal2"]["CruiseState"] == AccState.FAULTED or
                      pt_cp.vl["EBCMFrictionBrakeStatus"]["FrictionBrakeUnavailable"] == 1)

    ret.cruiseState.enabled = pt_cp.vl["AcceleratorPedal2"]["CruiseState"] != AccState.OFF
    ret.cruiseState.standstill = pt_cp.vl["AcceleratorPedal2"]["CruiseState"] == AccState.STANDSTILL
    if self.CP.networkLocation == NetworkLocation.fwdCamera and not self.CP.flags & GMFlags.NO_CAMERA:
      # OPGM variables
      if self.CP.carFingerprint not in (ALT_ACCS | CC_ONLY_CAR):
        ret.cruiseState.speed = cam_cp.vl["ASCMActiveCruiseControlStatus"]["ACCSpeedSetpoint"] * CV.KPH_TO_MS
      elif self.CP.carFingerprint in ALT_ACCS:
        ret.cruiseState.speed = pt_cp.vl["ECMCruiseControl"]["CruiseSetSpeed"] * CV.KPH_TO_MS

      if self.CP.carFingerprint not in (SDGM_CAR | ASCM_INT):
        ret.stockAeb = cam_cp.vl["AEBCmd"]["AEBCmdActive"] != 0

      # openpilot controls nonAdaptive when not pcmCruise. A Volt before 2019 has no non-adaptive mode and always reads 0
      if self.CP.pcmCruise and self.CP.carFingerprint not in (ALT_ACCS | ASCM_INT | CC_ONLY_CAR):
        ret.cruiseState.nonAdaptive = cam_cp.vl["ASCMActiveCruiseControlStatus"]["ACCCruiseState"] not in (2, 3)

      # FrogPilot variables
      if self.CP.carFingerprint in DISTANCE_MENU_CAR:
        self.fp_ret.leadDistanceBars = cam_cp.vl["ASCMActiveCruiseControlStatus"]["ACCGapLevel"]

    if self.CP.enableBsm:
      ret.leftBlindspot = pt_cp.vl["BCMBlindSpotMonitor"]["LeftBSM"] == 1
      ret.rightBlindspot = pt_cp.vl["BCMBlindSpotMonitor"]["RightBSM"] == 1

    if self.CP.carFingerprint in ASCM_INT or (self.CP.carFingerprint == CAR.CHEVROLET_VOLT_MODIFIED and self.CP.flags & GMFlags.HAS_PEDAL):
      # The loose push rod above also turns on the ECM's brake flag, so this reads the brake module's pedal position, at 8 as stock reads the ECM's
      ret.brakePressed = pt_cp.vl["EBCMBrakePedalPosition"]["BrakePedalPosition"] >= 8

    # OPGM variables
    if self.CP.carFingerprint in CC_ONLY_CAR:
      if len(pt_cp.vl_all["ASCMSteeringButton"]["RollingCounter"]) > 0:
        self.button_msgs.append(copy.copy(pt_cp.vl["ASCMSteeringButton"]))

      # Without ACC, the brake module can report ACC braking as unavailable for the whole drive
      if self.CP.carFingerprint == CAR.CHEVROLET_SUBURBAN_CC:
        ret.accFaulted = pt_cp.vl["AcceleratorPedal2"]["CruiseState"] == AccState.FAULTED
      else:
        ret.accFaulted = False
        ret.cruiseState.enabled = pt_cp.vl["ECMEngineStatus"]["CruiseActive"] != 0

      ret.cruiseState.speed = pt_cp.vl["ECMCruiseControl"]["CruiseSetSpeed"] * CV.KPH_TO_MS

    if self.CP.flags & GMFlags.HAS_PEDAL:
      ret.gas = (pt_cp.vl["GAS_SENSOR"]["INTERCEPTOR_GAS"] + pt_cp.vl["GAS_SENSOR"]["INTERCEPTOR_GAS2"]) // 2
      ret.gasPressed = ret.gas > 550

      # FrogPilot variables
      self.fp_ret.pedalFaulted = pt_cp.vl["GAS_SENSOR"]["STATE"] != 0

    # FrogPilot variables
    if self.CP.flags & GMFlags.PEDAL_LONG:
      self.fp_ret.singlePedalMode = pt_cp.vl["EVDriveMode"]["SinglePedalModeActive"] == 1

      self.motor_accel = pt_cp.vl["MotorTorque"]["MotorTorque"] * frogpilot_gm_tune.MOTOR_ACCEL_PER_COUNT
      self.motor_accel_floor = pt_cp.vl["DriverTorqueRequest"]["DriverTorqueFloor"] * frogpilot_gm_tune.MOTOR_ACCEL_PER_COUNT
      self.motor_accel_request = pt_cp.vl["DriverTorqueRequest"]["DriverTorqueRequest"] * frogpilot_gm_tune.MOTOR_ACCEL_PER_COUNT
      self.pedal_position = pt_cp.vl["AcceleratorPedal2"]["AcceleratorPedal2"] / 254

    return ret

  @staticmethod
  def get_cam_can_parser(CP):
    messages = []
    if CP.networkLocation == NetworkLocation.fwdCamera and not CP.flags & GMFlags.NO_CAMERA:
      messages += [
        ("ASCMLKASteeringCmd", 10),
        ("ASCMActiveCruiseControlStatus", 25),
      ]
      if CP.carFingerprint not in (SDGM_CAR | ASCM_INT):
        messages += [
          ("AEBCmd", 10),
        ]

      # OPGM variables
      if CP.carFingerprint in (ALT_ACCS | CC_ONLY_CAR):
        messages.remove(("ASCMActiveCruiseControlStatus", 25))

    return CANParser(DBC[CP.carFingerprint]["pt"], messages, CanBus.CAMERA)

  @staticmethod
  def get_can_parser(CP):
    messages = [
      ("BCMTurnSignals", 1),
      ("ECMPRDNL2", 10),
      ("PSCMStatus", 10),
      ("ESPStatus", 10),
      ("BCMDoorBeltStatus", 10),
      ("BCMGeneralPlatformStatus", 10),
      ("EBCMWheelSpdFront", 20),
      ("EBCMWheelSpdRear", 20),
      ("EBCMFrictionBrakeStatus", 20),
      ("AcceleratorPedal2", 33),
      ("ASCMSteeringButton", 33),
      ("ECMEngineStatus", 100),
      ("PSCMSteeringAngle", 100),
      ("ECMAcceleratorPos", 80),
    ]

    if CP.enableBsm:
      messages.append(("BCMBlindSpotMonitor", 10))

    # Used to read back last counter sent to PT by camera
    if CP.networkLocation == NetworkLocation.fwdCamera:
      messages += [
        ("ASCMLKASteeringCmd", 0),
      ]

    if CP.transmissionType == TransmissionType.direct:
      messages.append(("EBCMRegenPaddle", 50))

    if CP.carFingerprint in ALT_ACCS:
      messages.append(("ECMCruiseControl", 10))

    if CP.carFingerprint in ASCM_INT:
      messages.remove(("ECMAcceleratorPos", 80))
      messages += [
        ("EBCMBrakePedalPosition", 100),
        ("ECMAcceleratorPos", 0),
      ]

    # OPGM variables
    if CP.flags & GMFlags.HAS_PEDAL:
      messages.append(("GAS_SENSOR", 50))

      if CP.carFingerprint == CAR.CHEVROLET_VOLT_MODIFIED:
        messages.append(("EBCMBrakePedalPosition", 100))

    if CP.carFingerprint in CC_ONLY_CAR:
      messages.remove(("ECMAcceleratorPos", 80))
      messages.append(("ECMAcceleratorPos", 0))
      messages.append(("ECMCruiseControl", 10))

    if CP.carFingerprint in SDGM_CAR:
      messages.remove(("AcceleratorPedal2", 33))
      messages.remove(("ECMEngineStatus", 100))
      messages.remove(("ECMPRDNL2", 10))

      messages += [
        ("AcceleratorPedal2", 40),
        ("ECMEngineStatus", 80),
        ("ECMPRDNL2", 40),
      ]

    # FrogPilot variables
    if CP.flags & GMFlags.PEDAL_LONG:
      messages += [
        ("DriverTorqueRequest", 33),
        ("EVDriveMode", 0),
        ("MotorTorque", 80),
      ]

    return CANParser(DBC[CP.carFingerprint]["pt"], messages, CanBus.POWERTRAIN)

  @staticmethod
  def get_loopback_can_parser(CP):
    messages = [
      ("ASCMLKASteeringCmd", 0),
    ]

    return CANParser(DBC[CP.carFingerprint]["pt"], messages, CanBus.LOOPBACK)
