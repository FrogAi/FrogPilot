from cereal import car
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.selfdrive.car.psa.values import DBC, CarControllerParams
from openpilot.selfdrive.car.interfaces import CarStateBase

GearShifter = car.CarState.GearShifter


class CarState(CarStateBase):
  def update(self, cp, cp_cam, cp_adas):
    ret = car.CarState.new_message()

    # car speed
    ret.vEgoRaw = cp.vl['HS2_DYN_ABR_38D']['VITESSE_VEHICULE_ROUES'] * CV.KPH_TO_MS
    ret.vEgo, ret.aEgo = self.update_speed_kf(ret.vEgoRaw)
    ret.yawRate = cp_adas.vl['HS2_DYN_UCF_MDD_32D']['VITESSE_LACET_BRUTE'] * CV.DEG_TO_RAD
    ret.standstill = ret.vEgoRaw == 0

    # gas
    ret.gasPressed = cp_cam.vl['DRIVER']['GAS_PEDAL'] > 0

    # brake
    ret.brakePressed = bool(cp_cam.vl['Dat_BSI']['P013_MainBrake'])
    ret.parkingBrake = cp.vl['Dyn_EasyMove']['P337_Com_stPrkBrk'] == 1 # 0: disengaged, 1: engaged, 3: brake actuator moving

    # steering wheel
    steering_alt = cp_cam.vl['STEERING_ALT']
    ret.steeringAngleDeg = steering_alt['ANGLE'] # EPS
    ret.steeringRateDeg = steering_alt['RATE'] * (1 - 2 * steering_alt['RATE_SIGN']) # convert [0,1] to [1,-1] EPS: rot. speed * rot. sign
    ret.steeringTorque = cp.vl['STEERING']['DRIVER_TORQUE']
    ret.steeringPressed = self.update_steering_pressed(abs(ret.steeringTorque) > CarControllerParams.STEER_DRIVER_ALLOWANCE, 5)
    self.eps_active = cp.vl['IS_DAT_DIRA']['EPS_STATE_LKA'] == 3 # 0: Unauthorized, 1: Authorized, 2: Available, 3: Active, 4: Defect
    ret.steerFaultTemporary = cp.vl['IS_DAT_DIRA']['EPS_STATE_LKA'] == 4

    # cruise
    ret.cruiseState.speed = cp_adas.vl['HS2_DAT_MDD_CMD_452']['SPEED_SETPOINT'] * CV.KPH_TO_MS # set to 255 when ACC is off, -2 kph offset from dash speed
    ret.cruiseState.enabled = cp_adas.vl['HS2_DAT_MDD_CMD_452']['RVV_ACC_ACTIVATION_REQ'] == 1
    ret.cruiseState.available = cp_adas.vl['HS2_DYN1_MDD_ETAT_2B6']['ACC_STATUS'] > 2
    ret.cruiseState.nonAdaptive = cp_adas.vl['HS2_DAT_MDD_CMD_452']['LONGITUDINAL_REGULATION_TYPE'] != 3 # 0: None, 1: CC, 2: Limiter, 3: ACC
    ret.cruiseState.standstill = bool(cp_adas.vl['HS2_DYN_UCF_MDD_32D']['VEHICLE_STANDSTILL'])
    ret.accFaulted = cp_adas.vl['HS2_DYN_UCF_MDD_32D']['ACC_ETAT_DECEL_OR_ESP_STATUS'] == 3 # 0: Inhibited, 1: Waiting, 2: Active, 3: Fault

    # gear
    if bool(cp_cam.vl['Dat_BSI']['P103_Com_bRevGear']):
      ret.gearShifter = GearShifter.reverse
    else:
      ret.gearShifter = GearShifter.drive

    # blinkers
    blinker = cp_cam.vl['HS2_DAT7_BSI_612']['CDE_CLG_ET_HDC']
    ret.leftBlinker = blinker == 1
    ret.rightBlinker = blinker == 2

    # lock info
    ret.doorOpen = any((cp_cam.vl['Dat_BSI']['DRIVER_DOOR'], cp_cam.vl['Dat_BSI']['PASSENGER_DOOR']))
    ret.seatbeltUnlatched = cp_cam.vl['RESTRAINTS']['DRIVER_SEATBELT'] != 2
    return ret

  @staticmethod
  def get_can_parser(CP):
    messages = [
      # sig_address, frequency
      ("Dyn_EasyMove", 50),
      ("HS2_DYN_ABR_38D", 25),
      ("IS_DAT_DIRA", 10),
      ("STEERING", 100),
    ]

    return CANParser(DBC[CP.carFingerprint]["pt"], messages, 0)

  @staticmethod
  def get_adas_can_parser(CP):
    messages = [
      ("HS2_DAT_MDD_CMD_452", 20),
      ("HS2_DYN1_MDD_ETAT_2B6", 50),
      ("HS2_DYN_UCF_MDD_32D", 50),
    ]

    return CANParser(DBC[CP.carFingerprint]["pt"], messages, 1)

  @staticmethod
  def get_cam_can_parser(CP):
    messages = [
      ("DRIVER", 10),
      ("Dat_BSI", 20),
      ("HS2_DAT7_BSI_612", 10),
      ("RESTRAINTS", 10),
      ("STEERING_ALT", 100),
    ]

    return CANParser(DBC[CP.carFingerprint]["pt"], messages, 2)
