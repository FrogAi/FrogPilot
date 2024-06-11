import json
import requests
import threading
import time

import cereal.messaging as messaging

from cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.common.swaglog import cloudlog
from openpilot.common.time import system_time_valid

from openpilot.frogpilot.common import frogpilot_api, frogpilot_paths, frogpilot_settings_copy, frogpilot_stats, frogpilot_variables
from openpilot.frogpilot.system.frogpilot_check_in import FrogPilotCheckIn
from openpilot.frogpilot.system.frogpilot_lock_doors_timer import FrogPilotLockDoorsTimer


class FrogPilotD:
  def __init__(self):
    self.awaiting_car_params = False
    self.started = False

    self.drive = None

    self.params = Params()
    self.params_copy = Params(frogpilot_paths.settings_copy_dir())

    self.frogpilot_api = frogpilot_api.FrogPilotAPI(self.params)

    self.check_in = FrogPilotCheckIn(self.frogpilot_api, self.params, self.params_copy)

    self.lock_doors_timer = FrogPilotLockDoorsTimer(self.params)

    self.pm = messaging.PubMaster(["frogpilotToggles"])
    self.sm = messaging.SubMaster(["carParams", "deviceState", "frogpilotUIRequest", "pandaStates"])

    self.rk = Ratekeeper(10)

    self.update_toggles()

  def register(self):
    retry_delay = frogpilot_api.RETRY_DELAY

    while True:
      # Signing takes the right time, which the device gets a few seconds after there's internet
      while self.sm["deviceState"].networkType == log.DeviceState.NetworkType.none or not system_time_valid():
        time.sleep(1)

      try:
        if self.frogpilot_api.register():
          self.check_in.due = True

          return
      except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError, requests.Timeout):
        pass
      except Exception:
        cloudlog.exception("Failed to sign up with FrogPilot")

        return

      wait = self.frogpilot_api.next_sign_up - time.monotonic()

      if wait > 0:
        time.sleep(wait)
      else:
        time.sleep(retry_delay)

        retry_delay = min(retry_delay * 2, frogpilot_api.RETRY_DELAY_MAX)

  def run(self):
    threading.Thread(daemon=True, target=self.register).start()

    while True:
      self.step()

      self.rk.keep_time()

  def step(self):
    self.sm.update(0)

    started_prev = self.started
    self.started = self.sm["deviceState"].started

    if self.started != started_prev:
      self.awaiting_car_params = self.started

    car_params_arrived = self.awaiting_car_params and self.sm.updated["carParams"]

    if car_params_arrived:
      self.awaiting_car_params = False

    toggles_outdated = car_params_arrived or self.sm.updated["frogpilotUIRequest"] or self.started != started_prev

    if toggles_outdated:
      share_data_prev = self.toggles["share_frogpilot_data"]

      self.update_toggles()

      self.check_in.due |= self.toggles["share_frogpilot_data"] != share_data_prev

    if self.drive is None and self.started and self.check_in.stats_lock.acquire(blocking=False):
      # Each drive has its own reader, which starts empty, so the last drive's messages never count
      self.drive = frogpilot_stats.FrogPilotDrive(self.params, messaging.SubMaster([*frogpilot_stats.DRIVE_SERVICES, *frogpilot_stats.GPS_SERVICES]))
    elif self.drive is not None and not self.started:
      self.drive.save(block=True)
      frogpilot_settings_copy.update(self.params, self.params_copy)

      self.check_in.due = True
      self.check_in.position = self.drive.position or self.check_in.position
      self.check_in.stats_lock.release()

      self.drive = None

    if self.drive is not None:
      self.drive.update()

    self.check_in.step(self.sm["deviceState"])
    self.lock_doors_timer.step(self.toggles["lock_doors_timer"], self.sm)

    # frogpilotToggles - sent every second or on change
    if self.sm.frame % 10 == 0 or toggles_outdated:
      msg = messaging.new_message("frogpilotToggles", valid=True)
      msg.frogpilotToggles.toggles = self.toggles_json

      self.pm.send("frogpilotToggles", msg)

    if self.sm.updated["frogpilotUIRequest"]:
      frogpilot_settings_copy.update(self.params, self.params_copy)

  def update_toggles(self):
    self.toggles = frogpilot_variables.compute_toggles(self.params)

    self.toggles_json = json.dumps(self.toggles)


def main():
  FrogPilotD().run()
