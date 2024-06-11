import requests
import threading
import time

import cereal.messaging as messaging

from cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.common.swaglog import cloudlog
from openpilot.common.time import system_time_valid

from openpilot.frogpilot.common import frogpilot_api, frogpilot_stats
from openpilot.frogpilot.system.frogpilot_check_in import FrogPilotCheckIn


class FrogPilotD:
  def __init__(self):
    self.drive = None

    self.params = Params()

    self.frogpilot_api = frogpilot_api.FrogPilotAPI(self.params)

    self.check_in = FrogPilotCheckIn(self.frogpilot_api, self.params)

    self.pm = messaging.PubMaster(["frogpilotToggles"])
    self.sm = messaging.SubMaster(["carParams", "deviceState", "frogpilotUIRequest"])

    self.rk = Ratekeeper(10)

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

    if self.drive is None and self.started and self.check_in.stats_lock.acquire(blocking=False):
      # Each drive has its own reader, which starts empty, so the last drive's messages never count
      self.drive = frogpilot_stats.FrogPilotDrive(self.params, messaging.SubMaster([*frogpilot_stats.DRIVE_SERVICES, *frogpilot_stats.GPS_SERVICES]))
    elif self.drive is not None and not self.started:
      self.drive.save(block=True)

      self.check_in.due = True
      self.check_in.position = self.drive.position or self.check_in.position
      self.check_in.stats_lock.release()

      self.drive = None

    if self.drive is not None:
      self.drive.update()

    self.check_in.step(self.sm["deviceState"])


def main():
  FrogPilotD().run()
