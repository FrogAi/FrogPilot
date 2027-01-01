import numpy as np
from opendbc.can import CANPacker
from opendbc.car import Bus, create_gas_interceptor_command, DT_CTRL, structs
from opendbc.car.lateral import apply_driver_steer_torque_limits
from opendbc.car.gm import gmcan
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.gm.values import CC_ONLY_CAR, DBC, GENTLE_CRUISE_CAR, CanBus, CarControllerParams, CruiseButtons, GMFlags
from opendbc.car.interfaces import CarControllerBase

from openpilot.frogpilot.car.tunes import frogpilot_gm_tune, frogpilot_tune_utilities

VisualAlert = structs.CarControl.HUDControl.VisualAlert
NetworkLocation = structs.CarParams.NetworkLocation
LongCtrlState = structs.CarControl.Actuators.LongControlState

# Camera cancels up to 0.1s after brake is pressed, ECM allows 0.5s
CAMERA_CANCEL_DELAY_FRAMES = 10
# Enforce a minimum interval between steering messages to avoid a fault
MIN_STEER_MSG_INTERVAL_MS = 15

# OPGM variables
CANCEL_ACCEL = -CV.MPH_TO_MS  # m/s^2, OPGM's. Wanting to brake harder once cruise can't slow the car any more hands it back to the driver
GAS_CANCEL_ACCEL = -0.25      # m/s^2, simulated: 0.15 and 0.2 cancel more often behind steady 24 to 26 mph traffic, and for no more cars that stop

CANCEL_INTERVAL = 0.04    # s, comma's shortest wait before CANCEL
SET_SPEED_INTERVAL = 0.2  # s, OPGM's shortest wait between presses of SET or RES

STANDSTILL_PEDAL = 18 / 255  # OPGM's tap that has the car's own cruise let go of a stop

# FrogPilot variables
CRUISE_OFF_MESSAGES = 5  # 0.2 s, since the slowest of 48 logged answers took 0.11 s


class CarController(CarControllerBase):
  def __init__(self, dbc_names, CP):
    super().__init__(dbc_names, CP)
    self.start_time = 0.
    self.apply_torque_last = 0
    self.apply_gas = 0
    self.apply_brake = 0
    self.last_steer_frame = 0
    self.last_button_frame = 0
    self.cancel_counter = 0

    self.lka_steering_cmd_counter = 0
    self.lka_icon_status_last = (False, False)

    self.params = CarControllerParams(self.CP)

    self.packer_pt = CANPacker(DBC[self.CP.carFingerprint][Bus.pt])
    self.packer_obj = CANPacker(DBC[self.CP.carFingerprint][Bus.radar])
    self.packer_ch = CANPacker(DBC[self.CP.carFingerprint][Bus.chassis])

    # OPGM variables
    self.was_engaged = False

    # FrogPilot variables
    self.cruise_off_messages = 0

    self.pedal_controller = frogpilot_gm_tune.FrogPilotPedalController(self.CP.longitudinalActuatorDelay)

  def update(self, CC, CS, now_nanos, frogpilot_toggles):
    actuators = CC.actuators
    hud_control = CC.hudControl
    hud_alert = hud_control.visualAlert
    hud_v_cruise = hud_control.setSpeed
    if hud_v_cruise > 70:
      hud_v_cruise = 0

    # Send CAN commands.
    can_sends = []

    # Steering (Active: 50Hz, inactive: 10Hz)
    steer_step = self.params.STEER_STEP if CC.latActive else self.params.INACTIVE_STEER_STEP

    if self.CP.networkLocation == NetworkLocation.fwdCamera:
      # Also send at 50Hz:
      # - on startup, first few msgs are blocked
      # - until we're in sync with camera so counters align when relay closes, preventing a fault.
      #   openpilot can subtly drift, so this is activated throughout a drive to stay synced
      out_of_sync = self.lka_steering_cmd_counter % 4 != (CS.cam_lka_steering_cmd_counter + 1) % 4
      if CS.loopback_lka_steering_cmd_ts_nanos == 0 or out_of_sync:
        steer_step = self.params.STEER_STEP

    self.lka_steering_cmd_counter += 1 if CS.loopback_lka_steering_cmd_updated else 0

    # Avoid GM EPS faults when transmitting messages too close together: skip this transmit if we
    # received the ASCMLKASteeringCmd loopback confirmation too recently
    last_lka_steer_msg_ms = (now_nanos - CS.loopback_lka_steering_cmd_ts_nanos) * 1e-6
    if (self.frame - self.last_steer_frame) >= steer_step and last_lka_steer_msg_ms > MIN_STEER_MSG_INTERVAL_MS:
      # Initialize ASCMLKASteeringCmd counter using the camera until we get a msg on the bus
      if CS.loopback_lka_steering_cmd_ts_nanos == 0:
        self.lka_steering_cmd_counter = CS.pt_lka_steering_cmd_counter + 1

      if CC.latActive:
        new_torque = int(round(actuators.torque * self.params.STEER_MAX))
        apply_torque = apply_driver_steer_torque_limits(new_torque, self.apply_torque_last, CS.out.steeringTorque, self.params)
      else:
        apply_torque = 0

      self.last_steer_frame = self.frame
      self.apply_torque_last = apply_torque
      idx = self.lka_steering_cmd_counter % 4
      can_sends.append(gmcan.create_steering_control(self.packer_pt, CanBus.POWERTRAIN, apply_torque, idx, CC.latActive))

    if self.CP.openpilotLongitudinalControl:
      # Gas/regen, brakes, and UI commands - all at 25Hz
      if self.frame % 4 == 0 and self.CP.carFingerprint not in CC_ONLY_CAR:
        stopping = actuators.longControlState == LongCtrlState.stopping
        if not CC.longActive:
          # ASCM sends max regen when not enabled
          self.apply_gas = self.params.INACTIVE_REGEN
          self.apply_brake = 0
        # FrogPilot variables
        elif CS.out.standstill and (ignores_gas(CS.out) or stopping) and self.CP.flags & GMFlags.SNG:
          # Letting go of the brakes while gas is ignored would let the car roll on a hill
          if stopping:
            hold_accel = actuators.accel
          else:
            hold_accel = self.CP.stopAccel

          self.apply_gas = self.params.INACTIVE_REGEN
          self.apply_brake = max(self.apply_brake, int(round(np.interp(hold_accel, self.params.BRAKE_LOOKUP_BP, self.params.BRAKE_LOOKUP_V))))
        else:
          # FrogPilot variables
          level_target = actuators.accel
          if len(CC.orientationNED) == 3 and self.CP.flags & GMFlags.USE_PITCH:
            level_target += frogpilot_tune_utilities.get_accel_due_to_pitch(CC.orientationNED[1])

          self.apply_gas = float(np.interp(level_target, self.params.GAS_LOOKUP_BP, self.params.GAS_LOOKUP_V))

          # FrogPilot variables
          # The brakes make up for most of a climb by themselves, measured on four GM models, so they only get the slope downhill
          if level_target < self.params.GAS_LOOKUP_BP[0] or stopping:
            self.apply_brake = int(round(np.interp(min(actuators.accel, level_target), self.params.BRAKE_LOOKUP_BP, self.params.BRAKE_LOOKUP_V)))
          else:
            self.apply_brake = 0

          # Don't allow any gas above inactive regen while stopping
          # FIXME: brakes aren't applied immediately when enabling at a stop
          if stopping:
            self.apply_gas = self.params.INACTIVE_REGEN

        idx = (self.frame // 4) % 4

        at_full_stop = CC.longActive and CS.out.standstill
        near_stop = CC.longActive and (abs(CS.out.vEgo) < self.params.NEAR_STOP_BRAKE_PHASE)
        friction_brake_bus = CanBus.CHASSIS
        # GM Camera exceptions
        # TODO: can we always check the longControlState?
        if self.CP.networkLocation == NetworkLocation.fwdCamera:
          at_full_stop = at_full_stop and stopping
          friction_brake_bus = CanBus.POWERTRAIN

        # FrogPilot variables
        gas_regen_active = CC.enabled

        # Told that cruise is off for a moment, a 2017 Volt's ECM leaves its hold
        if self.CP.flags & GMFlags.SNG:
          # longControlState comes a frame late, so without the hold it can still be stopping when openpilot wants to go
          waiting = not CC.cruiseControl.resume and CS.out.cruiseState.standstill and stopping

          if not CS.out.standstill or waiting:
            self.cruise_off_messages = 0
          elif CC.cruiseControl.resume and CS.out.cruiseState.standstill and self.cruise_off_messages < CRUISE_OFF_MESSAGES:
            self.cruise_off_messages += 1
            gas_regen_active = False
          elif self.cruise_off_messages > 0:
            # A try is over once the car leaves its hold
            self.cruise_off_messages = CRUISE_OFF_MESSAGES

        # GasRegenCmdActive needs to be 1 to avoid cruise faults. It describes the ACC state, not actuation
        can_sends.append(gmcan.create_gas_regen_command(self.packer_pt, CanBus.POWERTRAIN, self.apply_gas, idx, gas_regen_active, at_full_stop))
        can_sends.append(gmcan.create_friction_brake_command(self.packer_ch, friction_brake_bus, self.apply_brake,
                                                             idx, CC.enabled, near_stop, at_full_stop, self.CP))

        # Send dashboard UI commands (ACC status)
        send_fcw = hud_alert == VisualAlert.fcw
        can_sends.append(gmcan.create_acc_dashboard_command(self.packer_pt, CanBus.POWERTRAIN, CC.enabled,
                                                            hud_v_cruise * CV.MS_TO_KPH, hud_control, send_fcw))

      # FrogPilot variables
      if self.frame % 4 == 0 and self.CP.flags & GMFlags.PEDAL_LONG:
        self.pedal_controller.update_load(CC, CS)

      # OPGM variables
      if self.frame % 4 == 0:
        if self.CP.flags & GMFlags.HAS_PEDAL:
          pedal_gas = 0.

          # openpilot can be on at a stop with the brake held, and lets go a moment after the regen paddle is pressed.
          # The panda blocks gas in both, and a pedal that gets no commands holds its last one, then faults
          if CC.longActive and not CS.fp_ret.pedalFaulted and not CS.out.brakePressed and not CS.out.regenBraking and self.CP.flags & GMFlags.PEDAL_LONG:
            # FrogPilot variables
            pedal_gas = self.pedal_controller.update(CC, CS)
          elif not CS.fp_ret.pedalFaulted and taps_pedal_at_stop(self.CP, CC, CS.out):
            pedal_gas = STANDSTILL_PEDAL
          else:
            self.pedal_controller.reset()

          can_sends.append(create_gas_interceptor_command(self.packer_pt, pedal_gas, self.frame // 4))

          # FrogPilot variables
          if self.CP.flags & GMFlags.PEDAL_LONG:
            self.apply_gas = pedal_gas

        # The car's set speed moves with the driver's press before openpilot's does, so wait rather than press it back. The press that turns
        # openpilot on counts too, since cruise turns on before its new set speed arrives. One held after openpilot turns off can't delay CANCEL
        if CS.cruise_buttons in (CruiseButtons.DECEL_SET, CruiseButtons.RES_ACCEL) and self.cancel_counter == 0 and self.CP.flags & GMFlags.CC_LONG:
          self.last_button_frame = self.frame

        if CC.longActive and CS.out.cruiseState.enabled and self.CP.flags & GMFlags.CC_LONG:
          set_speed_kph = CS.out.cruiseState.speed * CV.MS_TO_KPH

          # The ECM's set speed sits on a whole km/h on cars whose cruise steps in km/h
          if abs(set_speed_kph - round(set_speed_kph)) < 0.01:
            ms_to_cruise_unit = CV.MS_TO_KPH
          else:
            ms_to_cruise_unit = CV.MS_TO_MPH

          floor = round(self.CP.minEnableSpeed * ms_to_cruise_unit)
          set_speed = round(CS.out.cruiseState.speed * ms_to_cruise_unit)

          speed = CS.out.vEgo * ms_to_cruise_unit
          time_since_press = (self.frame - self.last_button_frame) * DT_CTRL

          # Cruise can't stop the car, so a forced slow-down or a soft disable holds one step above the floor
          if CC.driverMonitoringEscalation:
            lowest_set_speed = floor + 1
          else:
            lowest_set_speed = floor

          # Cruise can't slow the car any more at its lowest set speed, and the car may not take SET under the speed cruise can be turned on at
          at_floor = CS.out.vEgo < self.CP.minEnableSpeed or (set_speed <= floor and speed < floor + 1)

          button = None

          if at_floor and hands_back_to_slow(self.CP, CC) and time_since_press > CANCEL_INTERVAL:
            button = CruiseButtons.CANCEL
          elif time_since_press >= SET_SPEED_INTERVAL:
            # FrogPilot variables
            button = frogpilot_gm_tune.get_cruise_button(actuators.accel, speed, set_speed, lowest_set_speed, ms_to_cruise_unit)

          if button is not None:
            self.last_button_frame = self.frame
            can_sends.append(gmcan.create_no_acc_buttons(self.packer_pt, self.CP, CS, button))

      # Radar needs to know current speed and yaw rate (50hz),
      # and that ADAS is alive (10hz)
      if not self.CP.radarUnavailable:
        tt = self.frame * DT_CTRL
        time_and_headlights_step = 10
        if self.frame % time_and_headlights_step == 0:
          idx = (self.frame // time_and_headlights_step) % 4
          can_sends.append(gmcan.create_adas_time_status(CanBus.OBSTACLE, int((tt - self.start_time) * 60), idx))
          can_sends.append(gmcan.create_adas_headlights_status(self.packer_obj, CanBus.OBSTACLE))

        speed_and_accelerometer_step = 2
        if self.frame % speed_and_accelerometer_step == 0:
          idx = (self.frame // speed_and_accelerometer_step) % 4
          can_sends.append(gmcan.create_adas_steering_status(CanBus.OBSTACLE, idx))
          can_sends.append(gmcan.create_adas_accelerometer_speed_status(CanBus.OBSTACLE, abs(CS.out.vEgo), idx))

      if self.CP.networkLocation == NetworkLocation.gateway and self.frame % self.params.ADAS_KEEPALIVE_STEP == 0:
        can_sends += gmcan.create_adas_keepalive(CanBus.POWERTRAIN)

    elif self.CP.carFingerprint not in CC_ONLY_CAR:
      # While car is braking, cancel button causes ECM to enter a soft disable state with a fault status.
      # A delayed cancellation allows camera to cancel and avoids a fault when user depresses brake quickly
      self.cancel_counter = self.cancel_counter + 1 if CC.cruiseControl.cancel else 0

      # Stock longitudinal, integrated at camera
      if (self.frame - self.last_button_frame) * DT_CTRL > 0.04:
        if self.cancel_counter > CAMERA_CANCEL_DELAY_FRAMES:
          self.last_button_frame = self.frame
          can_sends.append(gmcan.create_buttons(self.packer_pt, CanBus.CAMERA, CS.buttons_counter, CruiseButtons.CANCEL))

    # OPGM variables
    if self.CP.carFingerprint in CC_ONLY_CAR:
      self.was_engaged = (CC.enabled or self.was_engaged) and CS.out.cruiseState.enabled

      if CC.cruiseControl.cancel and self.was_engaged:
        self.cancel_counter += 1
      else:
        self.cancel_counter = 0

      # The cars openpilot only steers get stock's wait above
      if self.CP.openpilotLongitudinalControl:
        cancel_delay = 0
      else:
        cancel_delay = CAMERA_CANCEL_DELAY_FRAMES

      if self.cancel_counter > cancel_delay and (self.frame - self.last_button_frame) * DT_CTRL > CANCEL_INTERVAL:
        self.last_button_frame = self.frame
        can_sends.append(gmcan.create_no_acc_buttons(self.packer_pt, self.CP, CS, CruiseButtons.CANCEL))

    if self.CP.networkLocation == NetworkLocation.fwdCamera:
      # Silence "Take Steering" alert sent by camera, forward PSCMStatus with HandsOffSWlDetectionStatus=1
      if self.frame % 10 == 0:
        can_sends.append(gmcan.create_pscm_status(self.packer_pt, CanBus.CAMERA, CS.pscm_status))

    new_actuators = actuators.as_builder()
    new_actuators.torque = self.apply_torque_last / self.params.STEER_MAX
    new_actuators.torqueOutputCan = self.apply_torque_last
    new_actuators.gas = self.apply_gas
    new_actuators.brake = self.apply_brake

    self.frame += 1
    return new_actuators, can_sends


# OPGM variables
def hands_back_to_slow(CP, CC):
  if CP.carFingerprint in GENTLE_CRUISE_CAR:
    cancel_accel = GAS_CANCEL_ACCEL
  else:
    cancel_accel = CANCEL_ACCEL

  return CC.actuators.accel < cancel_accel and not CC.driverMonitoringEscalation


def taps_pedal_at_stop(CP, CC, CS):
  return (CC.cruiseControl.resume and CC.longActive and CP.flags & GMFlags.HAS_PEDAL and not CP.flags & GMFlags.PEDAL_LONG and not CS.brakePressed and
          CS.cruiseState.standstill and not CS.regenBraking)


# FrogPilot variables
def ignores_gas(CS):
  # A 2017 Volt's ECM takes no gas in its hold or while its cruise is off
  return not CS.cruiseState.enabled or CS.cruiseState.standstill
