import numpy as np
from opendbc.can import CANPacker
from opendbc.car import Bus, DT_CTRL, make_tester_present_msg, rate_limit, structs
from opendbc.car.lateral import apply_driver_steer_torque_limits, apply_steer_angle_limits_vm, common_fault_avoidance, \
                                get_max_angle_delta_vm, get_max_angle_vm
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.common.filter_simple import FirstOrderFilter
from opendbc.car.hyundai import hyundaicanfd, hyundaican
from opendbc.car.hyundai.hyundaicanfd import CanBus
from opendbc.car.hyundai.values import HyundaiFlags, Buttons, CarControllerParams, CAR
from opendbc.car.interfaces import CarControllerBase
from opendbc.car.vehicle_model import VehicleModel

VisualAlert = structs.CarControl.HUDControl.VisualAlert
LongCtrlState = structs.CarControl.Actuators.LongControlState

# EPS faults if you apply torque while the steering angle is above 90 degrees for more than 1 second
# All slightly below EPS thresholds to avoid fault
MAX_ANGLE = 85
MAX_ANGLE_FRAMES = 89
MAX_ANGLE_CONSECUTIVE_FRAMES = 2

# On some HKG CAN and CAN FD cars, the cancel button (CF_Clu_CruiseSwState / CRUISE_BUTTONS = 4) is
# a pause/resume toggle, not a dedicated cancel. Firing it mid-brake inadvertently can cause a re-enable attempt
# and triggers the "SCC Conditions Not Met" alert. Delaying the button send lets factory SCC disengage
# naturally on brake press. We send ~100 ms later if it fails to do so, or if we want to cancel for another reason.
CANCEL_BUTTON_DELAY_FRAMES = 10

# As the car speeds up, the angle at the lateral accel limit can shrink faster than the lateral jerk limit lets the command follow.
# Taken at the speed this far ahead it doesn't, at any speed and steady acceleration (8/27 s is the least that does it)
ANGLE_LIMIT_LOOKAHEAD = 0.3  # s


def get_safety_CP():
  # match safety: Kia's own steer ratio and wheelbase for the 2025 EV6 GT. No car with CANFD_ANGLE_STEERING turns more at the same angle
  from opendbc.car.hyundai.interface import CarInterface
  CP = CarInterface.get_non_essential_params(CAR.GENESIS_GV80_2025)
  CP.steerRatio = 12.56
  CP.wheelbase = 2.90
  CP.centerToFront = CP.wheelbase * 0.4
  return CP


def apply_accel_steer_angle_limits(apply_angle, apply_angle_last, v_ego_raw, a_ego, steering_angle, lat_active, limits, VM):
  # speeding up in a turn at the limit, the shared limits alone bring the angle back faster than safety allows
  new_apply_angle = apply_steer_angle_limits_vm(apply_angle, apply_angle_last, v_ego_raw, steering_angle, lat_active, limits, VM)

  if lat_active:
    v_ego_raw = max(v_ego_raw, 1)
    max_angle = get_max_angle_vm(v_ego_raw + max(a_ego, 0) * ANGLE_LIMIT_LOOKAHEAD, VM, limits)
    # safety takes 1 m/s off the speed
    max_angle_delta = get_max_angle_delta_vm(max(v_ego_raw - 1, 1), VM, limits)
    new_apply_angle = rate_limit(np.clip(new_apply_angle, -max_angle, max_angle), apply_angle_last, -max_angle_delta, max_angle_delta)

  return float(new_apply_angle)


def compute_torque_reduction_gain(steering_torque, v_ego, last_gain):
  # how much of its torque the MDPS uses to follow the angle. Like stock, it gives way as the driver turns against it,
  # earlier at low speeds
  ceiling = np.interp(v_ego, [0.5, 1.5], [1.0, 0.85])  # full torque at near-stop
  shelf = np.interp(v_ego, [2, 11], [0.45, 0.6])
  floor = np.interp(v_ego, [2, 22], [0.1, 0.3])

  bp1 = np.interp(v_ego, [2, 11], [75, 125])
  bp2 = np.interp(v_ego, [2, 11], [125, 150])
  bp3 = np.interp(v_ego, [2, 11], [175, 275])
  bp4 = np.interp(v_ego, [2, 22], [400, 700])
  target = np.interp(abs(steering_torque), [bp1, bp2, bp3, bp4], [ceiling, shelf, shelf, floor])

  gain = rate_limit(target, last_gain, -0.014, 0.004)
  return round(gain / 0.004) * 0.004


def process_hud_alert(enabled, fingerprint, hud_control):
  sys_warning = (hud_control.visualAlert in (VisualAlert.steerRequired, VisualAlert.ldw))

  # initialize to no line visible
  # TODO: this is not accurate for all cars
  sys_state = 1
  if hud_control.leftLaneVisible and hud_control.rightLaneVisible or sys_warning:  # HUD alert only display when LKAS status is active
    sys_state = 3 if enabled or sys_warning else 4
  elif hud_control.leftLaneVisible:
    sys_state = 5
  elif hud_control.rightLaneVisible:
    sys_state = 6

  # initialize to no warnings
  left_lane_warning = 0
  right_lane_warning = 0
  if hud_control.leftLaneDepart:
    left_lane_warning = 1 if fingerprint in (CAR.GENESIS_G90, CAR.GENESIS_G80) else 2
  if hud_control.rightLaneDepart:
    right_lane_warning = 1 if fingerprint in (CAR.GENESIS_G90, CAR.GENESIS_G80) else 2

  return sys_warning, sys_state, left_lane_warning, right_lane_warning


class CarController(CarControllerBase):
  def __init__(self, dbc_names, CP):
    super().__init__(dbc_names, CP)
    self.CAN = CanBus(CP)
    self.params = CarControllerParams(CP)
    self.packer = CANPacker(dbc_names[Bus.pt])
    self.angle_limit_counter = 0

    self.accel_last = 0
    self.apply_torque_last = 0
    self.car_fingerprint = CP.carFingerprint
    self.last_button_frame = 0
    self.cancel_counter = 0

    self.angle_filter = FirstOrderFilter(0.0, 0.1, DT_CTRL)
    self.apply_angle_last = 0
    self.lat_active_last = False
    self.torque_reduction_gain_last = 0

    if CP.flags & HyundaiFlags.CANFD_ANGLE_STEERING:
      self.VM = VehicleModel(get_safety_CP())

  def update_angle_steering(self, CC, CS):
    # engaging while the driver steers can start beyond the lateral accel limit, and safety blocks those commands.
    # wait for the driver to release the wheel, and for it to be back inside the limit
    max_angle = min(get_max_angle_vm(max(CS.out.vEgoRaw, 1), self.VM, self.params), self.params.ANGLE_LIMITS.STEER_ANGLE_MAX)
    can_start = not CS.out.steeringPressed and abs(CS.out.steeringAngleDeg) < max_angle
    lat_active = CC.latActive and (self.lat_active_last or can_start)

    # safety resets to its latest measured angle until controls are allowed, so send one more inactive command to start from the same angle
    lat_active, self.lat_active_last = lat_active and self.lat_active_last, lat_active

    if lat_active:
      # EPS is sensitive to small jitter from the model's angle at low speed. Smooth to fix uncomfortable response
      self.angle_filter.update_alpha(float(np.interp(CS.out.vEgo, [5, 10, 20], [0.2, 0.1, 0.0])))
      self.angle_filter.update(CC.actuators.steeringAngleDeg)
      self.torque_reduction_gain_last = compute_torque_reduction_gain(CS.out.steeringTorque, CS.out.vEgoRaw, self.torque_reduction_gain_last)
    else:
      self.angle_filter.x = CS.out.steeringAngleDeg
      self.torque_reduction_gain_last = 0

    self.apply_angle_last = apply_accel_steer_angle_limits(self.angle_filter.x, self.apply_angle_last, CS.out.vEgoRaw, CS.out.aEgo,
                                                           CS.out.steeringAngleDeg, lat_active, self.params, self.VM)
    return lat_active

  def update(self, CC, CS, now_nanos, frogpilot_toggles):
    actuators = CC.actuators
    hud_control = CC.hudControl

    # steering angle
    if self.CP.flags & HyundaiFlags.CANFD_ANGLE_STEERING:
      apply_steer_req = self.update_angle_steering(CC, CS)
      apply_torque = 0

    # steering torque
    else:
      # FrogPilot variables
      if self.params.TACO_TORQUE_HACK:
        self.params.update_taco_torque_hack(CS.out.vEgoRaw)
        self.apply_torque_last = min(max(self.apply_torque_last, -self.params.STEER_MAX), self.params.STEER_MAX)

      new_torque = int(round(actuators.torque * self.params.STEER_MAX))
      apply_torque = apply_driver_steer_torque_limits(new_torque, self.apply_torque_last, CS.out.steeringTorque, self.params)

      # >90 degree steering fault prevention
      self.angle_limit_counter, apply_steer_req = common_fault_avoidance(abs(CS.out.steeringAngleDeg) >= MAX_ANGLE, CC.latActive,
                                                                         self.angle_limit_counter, MAX_ANGLE_FRAMES,
                                                                         MAX_ANGLE_CONSECUTIVE_FRAMES)

      if not CC.latActive:
        apply_torque = 0

    self.apply_torque_last = apply_torque

    # accel + longitudinal
    accel = float(np.clip(actuators.accel, CarControllerParams.ACCEL_MIN, CarControllerParams.ACCEL_MAX))
    stopping = actuators.longControlState == LongCtrlState.stopping
    set_speed_in_units = hud_control.setSpeed * (CV.MS_TO_KPH if CS.is_metric else CV.MS_TO_MPH)

    can_sends = []

    # *** common hyundai stuff ***

    # tester present - w/ no response (keeps relevant ECU disabled)
    if self.frame % 100 == 0 and not (self.CP.flags & (HyundaiFlags.CANFD_CAMERA_SCC | HyundaiFlags.CAMERA_SCC)) and self.CP.openpilotLongitudinalControl:
      # for longitudinal control, either radar or ADAS driving ECU
      addr, bus = 0x7d0, self.CAN.ECAN if self.CP.flags & HyundaiFlags.CANFD else 0
      if self.CP.flags & HyundaiFlags.CANFD_LKA_STEER_MSG.value:
        addr, bus = 0x730, self.CAN.ECAN
      can_sends.append(make_tester_present_msg(addr, bus, suppress_response=True))

      # for blinkers
      if self.CP.flags & HyundaiFlags.CANFD_ENABLE_BLINKERS:
        can_sends.append(make_tester_present_msg(0x7b1, self.CAN.ECAN, suppress_response=True))

    # Delay the cancel button send so the brake can disengage factory SCC first.
    # Reset whenever openpilot is no longer requesting cancel.
    self.cancel_counter = self.cancel_counter + 1 if CC.cruiseControl.cancel else 0

    # *** CAN/CAN FD specific ***
    if self.CP.flags & HyundaiFlags.CANFD:
      can_sends.extend(self.create_canfd_msgs(apply_steer_req, apply_torque, set_speed_in_units, accel,
                                              stopping, hud_control, CS, CC))
    else:
      # Hold torque with induced temporary fault when cutting the actuation bit
      # FIXME: we don't use this with CAN FD?
      torque_fault = CC.latActive and not apply_steer_req

      can_sends.extend(self.create_can_msgs(apply_steer_req, apply_torque, torque_fault, set_speed_in_units, accel,
                                            stopping, hud_control, actuators, CS, CC))

    new_actuators = actuators.as_builder()
    new_actuators.torque = apply_torque / self.params.STEER_MAX
    new_actuators.torqueOutputCan = apply_torque
    new_actuators.accel = accel
    if self.CP.flags & HyundaiFlags.CANFD_ANGLE_STEERING:
      new_actuators.steeringAngleDeg = self.apply_angle_last

    self.frame += 1
    return new_actuators, can_sends

  def create_can_msgs(self, apply_steer_req, apply_torque, torque_fault, set_speed_in_units, accel, stopping, hud_control, actuators, CS, CC):
    can_sends = []

    # HUD messages
    sys_warning, sys_state, left_lane_warning, right_lane_warning = process_hud_alert(CC.enabled, self.car_fingerprint,
                                                                                      hud_control)

    if self.CP.flags & HyundaiFlags.CANFD_LKA_STEER_MSG:
      # cars with both CAN and CAN FD messages have LKA steering on CAN FD
      can_sends.extend(hyundaicanfd.create_steering_messages(self.packer, self.CP, self.CAN, CC.enabled, apply_steer_req, apply_torque))

      # prevent LFA from activating by sending "no lane lines detected" to ADAS ECU
      if self.frame % 5 == 0:
        can_sends.append(hyundaicanfd.create_suppress_lfa(self.packer, self.CAN, CS.lfa_block_msg, False))
    else:
      can_sends.append(hyundaican.create_lkas11(self.packer, self.frame, self.CP, apply_torque, apply_steer_req,
                                                torque_fault, CS.lkas11, sys_warning, sys_state, CC.enabled,
                                                hud_control.leftLaneVisible, hud_control.rightLaneVisible,
                                                left_lane_warning, right_lane_warning))

    # 100 Hz MDPS status for the camera, on the G90s whose radar sends FCA11
    if self.car_fingerprint == CAR.GENESIS_G90 and self.CP.flags & HyundaiFlags.USE_FCA and not self.CP.openpilotLongitudinalControl:
      can_sends.append(hyundaican.create_mdps12(self.packer, self.frame, CS.mdps12, self.CAN))

    # Button messages
    if not self.CP.openpilotLongitudinalControl:
      if self.cancel_counter > CANCEL_BUTTON_DELAY_FRAMES:
        can_sends.append(hyundaican.create_clu11(self.packer, self.frame, CS.clu11, Buttons.CANCEL, self.CP, self.CAN))
      elif CC.cruiseControl.resume:
        # send resume at a max freq of 10Hz
        if (self.frame - self.last_button_frame) * DT_CTRL > 0.1:
          # send 25 messages at a time to increases the likelihood of resume being accepted
          can_sends.extend([hyundaican.create_clu11(self.packer, self.frame, CS.clu11, Buttons.RES_ACCEL, self.CP, self.CAN)] * 25)
          if (self.frame - self.last_button_frame) * DT_CTRL >= 0.15:
            self.last_button_frame = self.frame

    if self.frame % 2 == 0 and self.CP.openpilotLongitudinalControl:
      # TODO: unclear if this is needed
      jerk = 3.0 if actuators.longControlState == LongCtrlState.pid else 1.0
      use_fca = self.CP.flags & HyundaiFlags.USE_FCA.value
      can_sends.extend(hyundaican.create_acc_commands(self.packer, CC.enabled, accel, jerk, int(self.frame / 2),
                                                      hud_control, set_speed_in_units, stopping,
                                                      CC.cruiseControl.override, use_fca, self.CP))

    # 20 Hz LFA MFA message
    if self.frame % 5 == 0 and self.CP.flags & HyundaiFlags.SEND_LFA.value:
      can_sends.append(hyundaican.create_lfahda_mfc(self.packer, CC.enabled, self.CP))

    # 5 Hz ACC options
    if self.frame % 20 == 0 and self.CP.openpilotLongitudinalControl:
      can_sends.extend(hyundaican.create_acc_opt(self.packer, self.CP))

    # 2 Hz front radar options
    if self.frame % 50 == 0 and self.CP.openpilotLongitudinalControl:
      can_sends.append(hyundaican.create_frt_radar_opt(self.packer))

    return can_sends

  def create_canfd_msgs(self, apply_steer_req, apply_torque, set_speed_in_units, accel, stopping, hud_control, CS, CC):
    can_sends = []

    lka_steering = self.CP.flags & HyundaiFlags.CANFD_LKA_STEER_MSG
    lka_steering_long = lka_steering and self.CP.openpilotLongitudinalControl

    # steering control
    if self.CP.flags & HyundaiFlags.CANFD_ANGLE_STEERING:
      can_sends.append(hyundaicanfd.create_angle_steering_message(self.packer, self.CP, self.CAN, CC.enabled, apply_steer_req, self.apply_angle_last,
                                                                  self.torque_reduction_gain_last))
    else:
      can_sends.extend(hyundaicanfd.create_steering_messages(self.packer, self.CP, self.CAN, CC.enabled, apply_steer_req, apply_torque))

    # prevent LFA from activating on LKA steering cars by sending "no lane lines detected" to ADAS ECU
    if self.frame % 5 == 0 and lka_steering:
      can_sends.append(hyundaicanfd.create_suppress_lfa(self.packer, self.CAN, CS.lfa_block_msg,
                                                        self.CP.flags & HyundaiFlags.CANFD_LKA_STEER_MSG_ALT))

    # LFA and HDA icons
    if self.CP.flags & HyundaiFlags.CCNC:
      can_sends.append(hyundaicanfd.create_ccnc_mdps(self.packer, self.CP, self.CAN, CS.mdps))
      if self.frame % 5 == 0:
        can_sends.extend(hyundaicanfd.create_ccnc_hud(self.packer, self.CAN, CS.ccnc_161, CS.ccnc_162, CC.latActive))
    elif self.frame % 5 == 0 and (not lka_steering or lka_steering_long):
      can_sends.append(hyundaicanfd.create_lfahda_cluster(self.packer, self.CAN, CC.enabled))

    # blinkers
    if lka_steering and self.CP.flags & HyundaiFlags.CANFD_ENABLE_BLINKERS:
      can_sends.extend(hyundaicanfd.create_spas_messages(self.packer, self.CAN, CC.leftBlinker, CC.rightBlinker))

    if self.CP.openpilotLongitudinalControl:
      if lka_steering:
        can_sends.extend(hyundaicanfd.create_adrv_messages(self.packer, self.CAN, self.frame))
      else:
        can_sends.extend(hyundaicanfd.create_fca_warning_light(self.packer, self.CAN, self.frame))
      if self.frame % 2 == 0:
        can_sends.append(hyundaicanfd.create_acc_control(self.packer, self.CAN, CC.enabled, self.accel_last, accel, stopping, CC.cruiseControl.override,
                                                         set_speed_in_units, hud_control))
        self.accel_last = accel
    else:
      # button presses
      if (self.frame - self.last_button_frame) * DT_CTRL > 0.25:
        # cruise cancel
        if CC.cruiseControl.cancel:
          # Here we send ACC message to cancel, not buttons. Don't delay
          if self.CP.flags & HyundaiFlags.CANFD_ALT_BUTTONS and not lka_steering:
            can_sends.append(hyundaicanfd.create_acc_cancel(self.packer, self.CP, self.CAN, CS.cruise_info))
            self.last_button_frame = self.frame
          elif self.cancel_counter > CANCEL_BUTTON_DELAY_FRAMES:
            for _ in range(20):
              can_sends.append(hyundaicanfd.create_buttons(self.packer, self.CP, self.CAN, CS.buttons_counter + 1, Buttons.CANCEL,
                                                           CS.buttons_alt_msg))
            self.last_button_frame = self.frame

        # cruise standstill resume
        elif CC.cruiseControl.resume:
          if self.CP.flags & HyundaiFlags.CANFD_ALT_BUTTONS and not lka_steering:
            # TODO: resume for alt button cars with LFA steering
            pass
          else:
            for _ in range(20):
              can_sends.append(hyundaicanfd.create_buttons(self.packer, self.CP, self.CAN, CS.buttons_counter + 1, Buttons.RES_ACCEL,
                                                           CS.buttons_alt_msg))
            self.last_button_frame = self.frame

    return can_sends
