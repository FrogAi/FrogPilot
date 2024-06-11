#!/usr/bin/env python3
import os
import time

import cereal.messaging as messaging

from cereal import car

from panda import ALTERNATIVE_EXPERIENCE

from openpilot.common.params import Params
from openpilot.common.realtime import config_realtime_process, Priority, Ratekeeper, DT_CTRL
from openpilot.common.swaglog import cloudlog

from openpilot.selfdrive.pandad import can_list_to_can_capnp
from openpilot.selfdrive.car.car_helpers import get_car, get_one_can
from openpilot.selfdrive.car.chrysler.values import ChryslerFlags
from openpilot.selfdrive.car.interfaces import CarInterfaceBase
from openpilot.selfdrive.controls.lib.events import Events

from openpilot.frogpilot.common import frogpilot_toggles_reader, frogpilot_utilities, frogpilot_variables

REPLAY = "REPLAY" in os.environ

EventName = car.CarEvent.EventName


class Car:
  CI: CarInterfaceBase

  def __init__(self, CI=None):
    self.can_sock = messaging.sub_sock('can', timeout=20)
    self.sm = messaging.SubMaster(['pandaStates', 'carControl', 'onroadEvents', 'frogpilotToggles'])
    self.pm = messaging.PubMaster(['sendcan', 'carState', 'carParams', 'carOutput', 'realfastCarState'])

    self.can_rcv_cum_timeout_counter = 0

    self.CC_prev = car.CarControl.new_message()
    self.CS_prev = car.CarState.new_message()
    self.initialized_prev = False

    self.last_actuators_output = car.CarControl.Actuators.new_message()

    self.params = Params()

    # FrogPilot variables
    picked_car = frogpilot_variables.get_param(self.params, "PickedCar") or {}

    if CI is None:
      # wait for one pandaState and one CAN packet
      print("Waiting for CAN messages...")
      get_one_can(self.can_sock)

      num_pandas = len(messaging.recv_one_retry(self.sm.sock['pandaStates']).pandaStates)
      experimental_long_allowed = self.params.get_bool("ExperimentalLongitudinalEnabled")
      self.CI, self.CP = get_car(self.can_sock, self.pm.sock['sendcan'], experimental_long_allowed, num_pandas,
                                 dsu_harness=frogpilot_variables.FrogPilotSettings(self.params).get_value("ToyotaDSUBypass"),
                                 picked_platform=picked_car.get("platform"))
    else:
      self.CI, self.CP = CI, CI.CP

    if self.CP.secOcRequired:
      # Copy user key if available
      try:
        with open("/cache/params/SecOCKey") as f:
          user_key = f.readline().strip()
          if len(user_key) == 32:
            self.params.put("SecOCKey", user_key)
      except Exception:
        pass

      secoc_key = self.params.get("SecOCKey", encoding='utf8')
      if secoc_key is not None:
        try:
          saved_secoc_key = bytes.fromhex(secoc_key.strip())
        except ValueError:
          saved_secoc_key = b""

        if len(saved_secoc_key) == 16:
          self.CP.secOcKeyAvailable = True
          self.CI.CS.secoc_key = saved_secoc_key
          if self.CI.CC is not None:
            self.CI.CC.secoc_key = saved_secoc_key
        else:
          cloudlog.warning("Saved SecOC key is invalid")

    # set alternative experiences from parameters
    self.disengage_on_accelerator = self.params.get_bool("DisengageOnAccelerator")
    self.CP.alternativeExperience = 0
    if not self.disengage_on_accelerator:
      self.CP.alternativeExperience |= ALTERNATIVE_EXPERIENCE.DISABLE_DISENGAGE_ON_GAS

    openpilot_enabled_toggle = self.params.get_bool("OpenpilotEnabledToggle")

    controller_available = self.CI.CC is not None and openpilot_enabled_toggle and not self.CP.dashcamOnly
    # without its key the car rejects our messages and faults
    controller_available = controller_available and (self.CP.secOcKeyAvailable or not self.CP.secOcRequired)

    # FrogPilot variables
    self.CI = frogpilot_utilities.apply_taco_torque_hack(self.CI, self.params)

    frogpilot_utilities.remember_pedal(self.CP, self.params)
    controller_available &= not frogpilot_utilities.is_pedal_missing(self.CP, self.params)

    self.CP.passive = not controller_available or self.CP.dashcamOnly
    if self.CP.passive:
      safety_config = car.CarParams.SafetyConfig.new_message()
      safety_config.safetyModel = car.CarParams.SafetyModel.noOutput
      self.CP.safetyConfigs = [safety_config]

    # Write previous route's CarParams
    prev_cp = self.params.get("CarParamsPersistent")
    if prev_cp is not None:
      # OPGM variables
      # A start that misses an add-on like a comma pedal gives the car its other name, which would drop the saved camera calibration and steering torque
      with car.CarParams.from_bytes(prev_cp) as msg:
        prev_CP = msg.as_builder()

      if prev_CP.carFingerprint.removesuffix("_MODIFIED") == self.CP.carFingerprint.removesuffix("_MODIFIED"):
        prev_CP.carFingerprint = self.CP.carFingerprint
        prev_cp = prev_CP.to_bytes()

      self.params.put("CarParamsPrevRoute", prev_cp)

    # Write CarParams for controls and radard
    cp_bytes = self.CP.to_bytes()
    self.params.put("CarParams", cp_bytes)
    self.params.put_nonblocking("CarParamsCache", cp_bytes)
    self.params.put_nonblocking("CarParamsPersistent", cp_bytes)

    self.events = Events()

    # card is driven by can recv, expected at 100Hz
    self.rk = Ratekeeper(100, print_delay_threshold=None)

    # RealFast variables
    self.newer_eps = self.CP.carName == "chrysler" and self.CP.flags & ChryslerFlags.RAM_1500_NEWER_EPS

    # FrogPilot variables
    self.car_confirmed = not picked_car or self.CP.fingerprintSource != car.CarParams.FingerprintSource.fixed

    self.frogpilot_toggles_reader = frogpilot_toggles_reader.FrogPilotTogglesReader(self.sm)

    self.fppm = messaging.PubMaster(["frogpilotCarState"])

  def state_update(self) -> car.CarState:
    """carState update loop, driven by can"""

    # Update carState from CAN
    can_strs = messaging.drain_sock_raw(self.can_sock, wait_for_one=True)
    CS = self.CI.update(self.CC_prev, can_strs)

    self.sm.update(0)

    can_rcv_valid = len(can_strs) > 0

    # Check for CAN timeout
    if not can_rcv_valid:
      self.can_rcv_cum_timeout_counter += 1

    if can_rcv_valid and REPLAY:
      self.can_log_mono_time = messaging.log_from_bytes(can_strs[0]).logMonoTime

    # FrogPilot variables
    self.frogpilot_toggles = self.frogpilot_toggles_reader.update()

    return CS

  def update_events(self, CS: car.CarState) -> car.CarState:
    self.events.clear()

    self.events.add_from_msg(CS.events)

    # Disable on rising edge of accelerator or brake. Also disable on brake when speed > 0
    if (CS.gasPressed and not self.CS_prev.gasPressed and self.disengage_on_accelerator) or \
      (CS.brakePressed and (not self.CS_prev.brakePressed or not CS.standstill)) or \
      (CS.regenBraking and (not self.CS_prev.regenBraking or not CS.standstill)):
      self.events.add(EventName.pedalPressed)

    CS.events = self.events.to_msg()

  def state_publish(self, CS: car.CarState):
    """carState and carParams publish loop"""

    # carParams - logged every 50 seconds (> 1 per segment)
    if self.sm.frame % int(50. / DT_CTRL) == 0:
      cp_send = messaging.new_message('carParams')
      cp_send.valid = True
      cp_send.carParams = self.CP
      self.pm.send('carParams', cp_send)

    # publish new carOutput
    co_send = messaging.new_message('carOutput')
    co_send.valid = self.sm.all_checks(['carControl'])
    co_send.carOutput.actuatorsOutput = self.last_actuators_output
    self.pm.send('carOutput', co_send)

    # RealFast variables
    if self.newer_eps:
      realfast_send = messaging.new_message("realfastCarState")
      realfast_send.valid = CS.canValid
      realfast_send.realfastCarState.minSteerSpeed = self.CI.CS.min_steer_speed
      realfast_send.realfastCarState.steeringAvailable = self.CI.CS.steering_available
      self.pm.send("realfastCarState", realfast_send)

    # FrogPilot variables
    fpcs_send = messaging.new_message("frogpilotCarState")
    fpcs_send.valid = CS.canValid
    fpcs_send.frogpilotCarState = self.CI.CS.fp_ret
    self.fppm.send("frogpilotCarState", fpcs_send)

    # kick off controlsd step while we actuate the latest carControl packet
    cs_send = messaging.new_message('carState')
    cs_send.valid = CS.canValid
    cs_send.carState = CS
    cs_send.carState.canErrorCounter = self.can_rcv_cum_timeout_counter
    cs_send.carState.cumLagMs = -self.rk.remaining * 1000.
    self.pm.send('carState', cs_send)

  def controls_update(self, CS: car.CarState, CC: car.CarControl):
    """control update loop, driven by carControl"""

    if not self.initialized_prev:
      # Initialize CarInterface, once controls are ready
      # TODO: this can make us miss at least a few cycles when doing an ECU knockout
      self.CI.init(self.CP, self.can_sock, self.pm.sock['sendcan'])
      # signal pandad to switch to car safety mode
      self.params.put_bool_nonblocking("ControlsReady", True)

    if self.sm.all_alive(['carControl']):
      # send car controls over can
      now_nanos = self.can_log_mono_time if REPLAY else int(time.monotonic() * 1e9)
      self.last_actuators_output, can_sends = self.CI.apply(CC, now_nanos, self.frogpilot_toggles)
      self.pm.send('sendcan', can_list_to_can_capnp(can_sends, msgtype='sendcan', valid=CS.canValid))

      self.CC_prev = CC

  def step(self):
    CS = self.state_update()

    self.update_events(CS)

    self.state_publish(CS)

    initialized = (not any(e.name == EventName.controlsInitializing for e in self.sm['onroadEvents']) and
                   self.sm.seen['onroadEvents'])

    # FrogPilot variables
    # Without openpilot's messages in its first few seconds, this car's cruise control locks itself for the whole drive
    if not initialized and self.CP.enableDsu:
      initialized = self.frogpilot_toggles is not None and self.sm.seen["carControl"]

    # A picked car starts only once all of its messages have come in
    self.car_confirmed |= CS.canValid
    initialized &= self.car_confirmed

    if not self.CP.passive and initialized:
      self.controls_update(CS, self.sm['carControl'])

    self.initialized_prev = initialized
    self.CS_prev = CS.as_reader()

  def card_thread(self):
    while True:
      self.step()
      self.rk.monitor_time()


def main():
  config_realtime_process(4, Priority.CTRL_HIGH)
  car = Car()
  car.card_thread()


if __name__ == "__main__":
  main()
