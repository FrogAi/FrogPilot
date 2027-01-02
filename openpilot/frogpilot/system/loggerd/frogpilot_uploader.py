import hmac
import io
import json
import os
import requests
import signal
import time

import openpilot.cereal.messaging as messaging

from contextlib import suppress

from openpilot.cereal import log
from openpilot.common.api import get_key_pair
from openpilot.common.hardware.hw import Paths
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.system.loggerd.uploader import listdir_by_creation
from openpilot.system.loggerd.xattr_cache import getxattr_uncached

from openpilot.frogpilot.common import frogpilot_api, frogpilot_paths
from openpilot.frogpilot.system.loggerd import frogpilot_log_filter

NetworkType = log.DeviceState.NetworkType

SHARE_ATTR_NAME = "user.frogpilot.share_log"


class FrogPilotUploader:
  def __init__(self):
    self.car_params = {}

    self.params = Params()

    self.frogpilot_api = frogpilot_api.FrogPilotAPI(self.params)

    self.sm = messaging.SubMaster(["deviceState"])

  def filter_segment(self, segment):
    drive, number = segment.rsplit("--", 1)

    try:
      with open(os.path.join(Paths.log_root(), segment, "rlog.zst"), "rb") as f:
        filtered_log, CP = frogpilot_log_filter.filter_log(f.read(), self.car_params.get(f"{drive}--{int(number) - 1}"))
    except Exception:
      cloudlog.exception(f"Failed to filter {segment}")

      return None

    self.car_params = {segment: CP}

    if CP is None:
      return None

    return filtered_log

  def request(self, send, is_final):
    retry_delay = frogpilot_api.RETRY_DELAY

    while True:
      self.wait_for_network()

      try:
        response = send()
      except (requests.RequestException, RuntimeError):
        response = None

      if response is not None and "Retry-After" in response.headers:
        time.sleep(int(response.headers["Retry-After"]))

        retry_delay = frogpilot_api.RETRY_DELAY
      elif response is not None and is_final(response.status_code):
        return response
      else:
        time.sleep(retry_delay)

        retry_delay = min(retry_delay * 2, frogpilot_api.RETRY_DELAY_MAX)

  def run(self):
    while segments := get_shared_segments():
      segment = next((segment for segment in segments if not os.path.exists(os.path.join(Paths.log_root(), segment, "rlog.lock"))), None)

      if segment is None:
        time.sleep(frogpilot_api.RETRY_DELAY)

        continue

      self.wait_for_network()

      filtered_log = self.filter_segment(segment)

      if filtered_log is not None and not self.share(segment, filtered_log):
        return

      with suppress(FileNotFoundError):
        os.removexattr(os.path.join(Paths.log_root(), segment), SHARE_ATTR_NAME)

  def share(self, segment, filtered_log):
    private_key = get_key_pair()[1]

    if private_key is None:
      return False

    drive, number = segment.rsplit("--", 1)

    details = json.dumps({"filter_version": frogpilot_log_filter.FILTER_VERSION}, separators=(",", ":"))

    file = {
      "car": self.car_params[segment].carFingerprint,
      "details": details,
      "drive": hmac.new(private_key.encode(), drive.encode(), "sha256").hexdigest()[:32],
      "kind": "log",
      "segment": int(number),
      "size": len(filtered_log),
    }

    body = json.dumps({"files": [file]}, separators=(",", ":")).encode()

    link_delay = 0

    while True:
      response = self.request(lambda: self.frogpilot_api.request("POST", "uploads", body),
                              lambda status_code: status_code == 200 or (400 <= status_code < 500 and status_code not in (408, 429)))

      if response.status_code != 200:
        return response.status_code != 401

      link = response.json()["links"][0]

      if link is None:
        return True

      # the timeout covers each piece of a file, but the whole of plain bytes
      response = self.request(lambda link=link: requests.put(link, data=io.BytesIO(filtered_log), headers={"x-amz-meta-capture": details},
                                                             timeout=frogpilot_api.REQUEST_TIMEOUT, verify=frogpilot_paths.SSL_CERTS_DIR),
                              lambda status_code: status_code in (200, 400, 403))

      if response.status_code == 200:
        return True

      time.sleep(link_delay)

      link_delay = min(max(link_delay * 2, frogpilot_api.RETRY_DELAY), frogpilot_api.RETRY_DELAY_MAX)

  def wait_for_network(self):
    self.sm.update(1000)

    while self.sm["deviceState"].networkMetered or self.sm["deviceState"].networkType not in (NetworkType.ethernet, NetworkType.wifi):
      time.sleep(frogpilot_api.RETRY_DELAY)

      self.sm.update(1000)


def get_shared_segments():
  segments = []
  for segment in listdir_by_creation(Paths.log_root()):
    with suppress(FileNotFoundError):
      if getxattr_uncached(os.path.join(Paths.log_root(), segment), SHARE_ATTR_NAME) is not None:
        segments.append(segment)

  return segments


def main():
  # Packing a log can't be interrupted otherwise, and the manager waits for this process when a drive starts
  signal.signal(signal.SIGINT, signal.SIG_DFL)

  FrogPilotUploader().run()
