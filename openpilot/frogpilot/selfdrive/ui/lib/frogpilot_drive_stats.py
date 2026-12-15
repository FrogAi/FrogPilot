import raylib_nb as rl
import requests
import threading

from openpilot.cereal import log
from openpilot.common.api import api_get
from openpilot.common.constants import CV
from openpilot.common.params import Params
from openpilot.common.realtime import drop_realtime
from openpilot.common.swaglog import cloudlog
from openpilot.common.time_helpers import system_time_valid
from openpilot.selfdrive.ui.lib.api_helpers import get_token
from openpilot.selfdrive.ui.lib.prime_state import PrimeState
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.athena.registration import UNREGISTERED_DONGLE_ID
from openpilot.system.ui.lib.multilang import tr

from openpilot.frogpilot.common import frogpilot_colors, frogpilot_stats

FROGPILOT_TITLE_COLOR = rl.Color(*frogpilot_colors.ACCENT_GREEN)


class FrogPilotDriveStats:
  def __init__(self):
    self.outdated = True

    self.params = Params()

    self.session = requests.Session()

    stats = self.params.get("ApiCache_DriveStats")

    if stats:
      self.openpilot_stats = convert_openpilot_stats(stats)
    else:
      self.openpilot_stats = [None, None]

    self.refresh()

  def fetch_openpilot_stats(self):
    drop_realtime()

    dongle_id = self.params.get("DongleId")

    if not dongle_id or dongle_id == UNREGISTERED_DONGLE_ID:
      return

    try:
      response = api_get(f"v1.1/devices/{dongle_id}/stats", access_token=get_token(dongle_id), session=self.session, timeout=PrimeState.API_TIMEOUT)
      response.raise_for_status()

      stats = response.json()
      openpilot_stats = convert_openpilot_stats(stats)

      if openpilot_stats != self.openpilot_stats:
        self.openpilot_stats = openpilot_stats

        self.params.put("ApiCache_DriveStats", stats, block=True)
    except Exception as e:
      cloudlog.error(f"Failed to fetch drive stats: {e}")

      self.outdated = True

  def get_groups(self):
    all_time, past_week = self.openpilot_stats

    if ui_state.is_metric:
      distance_label = tr("KM")
    else:
      distance_label = tr("Miles")

    groups = []
    for title, color, stats in (
      (tr("ALL TIME"), rl.WHITE, all_time),
      (tr("PAST WEEK"), rl.WHITE, past_week),
      ("FROGPILOT", FROGPILOT_TITLE_COLOR, self.frogpilot_stats),
    ):
      columns = []
      for key, label in (("FrogPilotDrives", tr("Drives")), ("FrogPilotMeters", distance_label), ("FrogPilotSeconds", tr("Hours"))):
        if stats is None:
          number = "--"
        else:
          number = frogpilot_stats.get_number_text(frogpilot_stats.get_number(ui_state.is_metric, key, stats.get(key, 0)))

        columns.append((number, label))

      groups.append((title, color, columns))

    return groups

  def refresh(self):
    self.frogpilot_stats = self.params.get("FrogPilotStats", return_default=True)

    if self.outdated and ui_state.sm["deviceState"].networkType != log.DeviceState.NetworkType.none and system_time_valid():
      self.outdated = False

      threading.Thread(daemon=True, target=self.fetch_openpilot_stats).start()


def convert_openpilot_stats(stats):
  return [
    {
      "FrogPilotDrives": stats[period]["routes"],
      "FrogPilotMeters": stats[period]["distance"] / CV.METER_TO_MILE,
      "FrogPilotSeconds": stats[period]["minutes"] * 60,
    }
    for period in ("all", "week")
  ]
