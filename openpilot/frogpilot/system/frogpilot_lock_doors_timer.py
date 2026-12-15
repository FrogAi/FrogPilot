import time

import openpilot.cereal.messaging as messaging

from opendbc.can import CANParser
from openpilot.cereal import log
from openpilot.selfdrive.monitoring.policy import DRIVER_MONITOR_SETTINGS
from openpilot.selfdrive.pandad import can_capnp_to_list, can_list_to_can_capnp

from openpilot.frogpilot.car.frogpilot_toyota_door_locks import LOCK_DOORS
from openpilot.frogpilot.common import frogpilot_variables


class FrogPilotLockDoorsTimer:
  def __init__(self, params):
    self.ignition = False

    self.wait = None

    self.params = params

    # A crash during a wait would leave the cameras on
    self.params.remove("LockDoorsPending")

  def is_ignition_on(self, sm):
    return any(ps.ignitionLine or ps.ignitionCan for ps in sm["pandaStates"] if ps.pandaType != log.PandaState.PandaType.unknown)

  def step(self, lock_doors_timer, sm):
    ignition_prev = self.ignition
    self.ignition = lock_doors_timer > 0 and self.is_ignition_on(sm)

    if self.wait is None:
      if ignition_prev and not self.ignition and lock_doors_timer > 0:
        self.params.put_bool("LockDoorsPending", True, block=True)

        self.wait = FrogPilotLockDoorsWait()
    elif self.ignition or lock_doors_timer == 0 or self.wait.step(lock_doors_timer, sm):
      self.params.remove("LockDoorsPending")

      self.wait = None


class FrogPilotLockDoorsWait:
  def __init__(self):
    self.messages_sent = 0

    self.last_sent = 0.0

    self.pm = None

    self.clear_since = time.monotonic()
    self.face_threshold = DRIVER_MONITOR_SETTINGS()._FACE_THRESHOLD
    self.start_time = time.monotonic()

    self.parser = CANParser("toyota_nodsu_pt_generated", [("BODY_CONTROL_STATE", 3), ("DOOR_LOCKS", 1)], 0)

    self.sm = messaging.SubMaster(["driverStateV2"])
    self.can_sock = messaging.sub_sock("can")

  def is_clear(self, sm):
    if self.parser.ts_nanos["BODY_CONTROL_STATE"]["DOOR_OPEN_FL"] == 0 or not self.sm.alive["driverStateV2"] or not sm.alive["deviceState"]:
      return False

    return sm["deviceState"].screenBrightnessPercent == 0 and not self.is_door_open() and not self.is_driver_seen()

  def is_door_open(self):
    # vl has the last reading there was, and vl_all has all of them since the last step
    for door in ["DOOR_OPEN_FL", "DOOR_OPEN_FR", "DOOR_OPEN_RL", "DOOR_OPEN_RR"]:
      if self.parser.vl["BODY_CONTROL_STATE"][door] or any(self.parser.vl_all["BODY_CONTROL_STATE"][door]):
        return True

    return False

  def is_driver_seen(self):
    if self.sm["driverStateV2"].wheelOnRightProb > 0.5:
      driver_data = self.sm["driverStateV2"].rightDriverData
    else:
      driver_data = self.sm["driverStateV2"].leftDriverData

    return driver_data.faceProb > self.face_threshold

  def send_lock(self):
    # A new sender takes sendcan from card.py, which may still be running when a wait begins, and card.py takes it back for the next drive
    if self.pm is None:
      self.pm = messaging.PubMaster(["sendcan"])

    self.pm.send("sendcan", can_list_to_can_capnp([LOCK_DOORS], msgtype="sendcan"))

  def step(self, lock_doors_timer, sm):
    self.parser.update(can_capnp_to_list(messaging.drain_sock_raw(self.can_sock)))
    self.sm.update(0)

    now = time.monotonic()

    if now - self.start_time >= frogpilot_variables.LOCK_DOORS_GIVE_UP_DELAY:
      return True

    # LOCK_STATUS is 0 when the doors are locked
    if self.messages_sent > 0 and 0 in self.parser.vl_all["DOOR_LOCKS"]["LOCK_STATUS"]:
      return True

    if not self.is_clear(sm):
      self.messages_sent = 0

      self.clear_since = now
    elif now - self.clear_since >= lock_doors_timer and now - self.last_sent >= frogpilot_variables.LOCK_DOORS_RETRY_DELAY:
      if self.messages_sent == frogpilot_variables.LOCK_DOORS_ATTEMPTS:
        return True

      self.send_lock()

      self.messages_sent += 1

      self.last_sent = now

    return False
