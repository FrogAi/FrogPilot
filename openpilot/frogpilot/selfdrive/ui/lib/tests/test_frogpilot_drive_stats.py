import io
import json
import os

os.environ["RAYLIB_BACKEND"] = "headless"

import requests

from requests.adapters import HTTPAdapter

from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.test import Mocker, OpenpilotTestCase
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.multilang import multilang

from openpilot.frogpilot.selfdrive.ui.lib import frogpilot_drive_stats

ANSWER = {
  "all": {
    "distance": 23940.2,
    "minutes": 46440,
    "routes": 1871,
  },
  "week": {
    "distance": 241.0,
    "minutes": 480,
    "routes": 19,
  },
}


def get_distances(drive_stats):
  return [columns[1] for _, _, columns in drive_stats.get_groups()]


def new_response():
  response = requests.Response()
  response.status_code = 200

  response.raw = io.BytesIO(json.dumps(ANSWER).encode())

  return response


class TestFrogPilotDriveStats(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    Mocker(self.addCleanup).patch.object(frogpilot_drive_stats, "get_token", return_value="token")

    Params().put("DongleId", "0123456789abcdef", block=True)

  def test_fetch_when_due(self, mocker):
    device_state = log.DeviceState.new_message()
    mocker.patch.object(ui_state.sm, "data", {**ui_state.sm.data, "deviceState": device_state})

    thread = mocker.patch.object(frogpilot_drive_stats.threading, "Thread")
    time_valid = mocker.patch.object(frogpilot_drive_stats, "system_time_valid")

    mocker.patch.object(HTTPAdapter, "send", side_effect=requests.ConnectionError)

    drive_stats = frogpilot_drive_stats.FrogPilotDriveStats()

    for network, valid, fetches in (
      ("none", True, 0),
      ("wifi", False, 0),
      ("wifi", True, 1),
      ("wifi", True, 1),
    ):
      device_state.networkType = network
      time_valid.return_value = valid

      drive_stats.refresh()

      assert thread.call_count == fetches, (network, valid, fetches)

    thread.call_args.kwargs["target"]()
    drive_stats.refresh()

    assert thread.call_count == 2

  def test_openpilot_stats(self, mocker):
    send = mocker.patch.object(HTTPAdapter, "send", side_effect=[new_response(), requests.ConnectionError])

    Params().put("FrogPilotStats", {"FrogPilotDrives": 412}, block=True)

    drive_stats = frogpilot_drive_stats.FrogPilotDriveStats()

    assert get_distances(drive_stats) == [("--", "Miles"), ("--", "Miles"), ("0", "Miles")]

    drive_stats.fetch_openpilot_stats()

    assert send.call_args.args[0].url.endswith("/v1.1/devices/0123456789abcdef/stats")
    assert [(title, columns) for title, _, columns in drive_stats.get_groups()] == [
      ("ALL TIME", [("1,871", "Drives"), ("23,940", "Miles"), ("774", "Hours")]),
      ("PAST WEEK", [("19", "Drives"), ("241", "Miles"), ("8", "Hours")]),
      ("FROGPILOT", [("412", "Drives"), ("0", "Miles"), ("0", "Hours")]),
    ]

    drive_stats.fetch_openpilot_stats()
    mocker.patch.object(ui_state, "is_metric", True)

    for case in (drive_stats, frogpilot_drive_stats.FrogPilotDriveStats()):
      assert get_distances(case) == [("38,528", "KM"), ("388", "KM"), ("0", "KM")]

    mocker.patch.object(multilang, "_translations", {",": "."})

    assert get_distances(drive_stats)[0] == ("38.528", "KM")

  def test_unchanged_openpilot_stats(self, mocker):
    params = Params()
    params.put("ApiCache_DriveStats", ANSWER, block=True)

    mocker.patch.object(HTTPAdapter, "send", return_value=new_response())

    drive_stats = frogpilot_drive_stats.FrogPilotDriveStats()
    params.remove("ApiCache_DriveStats")
    drive_stats.fetch_openpilot_stats()

    assert params.get("ApiCache_DriveStats") is None
