import copy

from cereal import car
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.selfdrive.car.byd.values import DBC, CarControllerParams as CCP
from openpilot.selfdrive.car.interfaces import CarStateBase

GearShifter = car.CarState.GearShifter

# BYD gear enum from DRIVE_STATE.GEAR
GEAR_MAP = {
  1: GearShifter.park,
  2: GearShifter.reverse,
  3: GearShifter.neutral,
  4: GearShifter.drive,
}


class CarState(CarStateBase):
  def __init__(self, CP):
    super().__init__(CP)
    self.lkas_hud = {}
    self.buttons_counter = 0
    self.eps_steering = False
    self.steer_fault_frames = 0

  def update(self, cp, cp_cam):
    ret = car.CarState.new_message()

    # speed
    speed_kph = cp.vl["WHEELSPEED_CLEAN"]["WHEELSPEED_CLEAN"]
    ret.vEgoRaw = speed_kph * CV.KPH_TO_MS * self.CP.wheelSpeedFactor
    ret.vEgo, ret.aEgo = self.update_speed_kf(ret.vEgoRaw)
    ret.standstill = speed_kph < 0.1
    ret.vEgoCluster = cp.vl["METER_SPEED"]["CLUSTER_SPEED"] * CV.KPH_TO_MS

    # steering wheel
    ret.steeringAngleDeg = cp.vl["STEER_MODULE_2"]["STEER_ANGLE_2"]
    # DRIVER_EPS_TORQUE in STEER_MODULE_2 misses a steady hold
    ret.steeringTorque = cp.vl["STEERING_TORQUE"]["DRIVER_TORQUE"]
    ret.steeringTorqueEps = cp.vl["STEERING_TORQUE"]["MAIN_TORQUE"]
    ret.steeringPressed = self.update_steering_pressed(abs(ret.steeringTorque) > CCP.STEER_DRIVER_OVERRIDE, 5)

    # LKS_PREPARED is only 0 while the EPS follows the angle, so it's also 1 before any engagement.
    # carcontroller knows when it was asked to, and starts the fault
    self.eps_steering = cp.vl["STEERING_TORQUE"]["LKS_PREPARED"] == 0
    self.steer_fault_frames = max(self.steer_fault_frames - 1, 0)
    ret.steerFaultTemporary = self.steer_fault_frames > 0

    # gas / brake. RAW_THROTTLE also follows ACC
    ret.gasPressed = cp.vl["PEDAL"]["GAS_PEDAL"] > 0
    ret.brakePressed = bool(cp.vl["DRIVE_STATE"]["BRAKE_PRESSED"])

    # gear
    ret.gearShifter = GEAR_MAP.get(int(cp.vl["DRIVE_STATE"]["GEAR"]), GearShifter.unknown)

    # blinkers
    ret.leftBlinker = bool(cp.vl["STALKS"]["LEFT_BLINKER"])
    ret.rightBlinker = bool(cp.vl["STALKS"]["RIGHT_BLINKER"])

    # blind spot monitor
    ret.leftBlindspot = cp.vl["BSD_RADAR"]["LEFT_APPROACH"] != 0
    ret.rightBlindspot = cp.vl["BSD_RADAR"]["RIGHT_APPROACH"] != 0

    # doors / belt
    ret.doorOpen = any((
      cp.vl["METER_CLUSTER"]["FRONT_LEFT_DOOR"],
      cp.vl["METER_CLUSTER"]["FRONT_RIGHT_DOOR"],
      cp.vl["METER_CLUSTER"]["BACK_LEFT_DOOR"],
      cp.vl["METER_CLUSTER"]["BACK_RIGHT_DOOR"],
    ))
    ret.seatbeltUnlatched = not bool(cp.vl["METER_CLUSTER"]["SEATBELT_DRIVER"])

    # cruise state: ACC messages come from camera bus on Atto 3
    # ACC_STATE: 0=OFF, 2=ACC_ON (available), 3=ACC_ACTIVE (enabled), 5=FORCE_ACCEL, 7=ERROR
    ret.cruiseState.speed = cp_cam.vl["ACC_HUD_ADAS"]["SET_SPEED"] * CV.KPH_TO_MS
    acc_state = int(cp_cam.vl["ACC_HUD_ADAS"]["ACC_STATE"])
    ret.cruiseState.available = acc_state in (2, 3, 5)
    ret.cruiseState.enabled = acc_state in (3, 5)
    ret.cruiseState.standstill = bool(cp_cam.vl["ACC_CMD"]["STANDSTILL_STATE"])

    # cancel continues the car's own button messages
    self.buttons_counter = int(cp.vl["PCM_BUTTONS"]["COUNTER"])

    # forward stock LKAS HUD
    self.lkas_hud = copy.copy(cp_cam.vl["LKAS_HUD_ADAS"])

    return ret

  @staticmethod
  def get_can_parser(CP):
    messages = [
      # sig_address, frequency
      ("BSD_RADAR", 20),
      ("DRIVE_STATE", 50),
      ("METER_CLUSTER", 20),
      ("METER_SPEED", 0),  # not known to be on every car. without it, the cluster speed is vEgo
      ("PCM_BUTTONS", 20),
      ("PEDAL", 50),
      ("STALKS", 20),
      ("STEERING_TORQUE", 50),
      ("STEER_MODULE_2", 100),
      ("WHEELSPEED_CLEAN", 50),
    ]

    return CANParser(DBC[CP.carFingerprint]["pt"], messages, 0)

  @staticmethod
  def get_cam_can_parser(CP):
    messages = [
      ("ACC_CMD", 50),
      ("ACC_HUD_ADAS", 50),
      ("LKAS_HUD_ADAS", 50),
    ]

    return CANParser(DBC[CP.carFingerprint]["pt"], messages, 2)
