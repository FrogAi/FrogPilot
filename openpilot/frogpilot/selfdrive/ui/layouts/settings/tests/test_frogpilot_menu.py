from opendbc.car.values import PLATFORMS
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.common import frogpilot_stats, frogpilot_variables
from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_menu

# comma body, mock, the platforms with no name, and one whose name stands for CHEVROLET_VOLT
UNLISTED_CAR = {"CHEVROLET_VOLT_ASCM", "COMMA_BODY", "HONDA_CIVIC_BOSCH_DIESEL", "HONDA_CRV_EU", "HONDA_CRV_SA", "HONDA_E_ADVANCE", "MOCK", "NISSAN_LEAF_IC"}


def check_parents(rows, parent):
  for row in rows:
    if "key" in row:
      setting = frogpilot_variables.SETTINGS[row["key"]]

      assert setting["parent"] == parent, row["key"]

      if parent is not None:
        assert setting["tuning_level"] >= frogpilot_variables.SETTINGS[parent]["tuning_level"], row["key"]

    if "rows" in row:
      check_parents(row["rows"], row.get("key", parent))
    elif "toggles" in row:
      check_parents(row["toggles"], row["key"])


class TestFrogPilotMenu(OpenpilotTestCase):
  def test_car_picks(self):
    picks = frogpilot_menu.get_car_picks()

    listed = {pick["platform"] for options in picks.values() for pick in options.values()}
    assert listed == {platform for platform in PLATFORMS if not platform.endswith("_MODIFIED")} - UNLISTED_CAR

    assert [make for make in picks if make in ("Buick", "BYD")] == ["Buick", "BYD"]
    assert "Ford F-150 Hybrid 2021-23" in picks["Ford"]  # a name that only init adds
    assert all(name.isascii() for options in picks.values() for name in options)  # every language's font has these letters

  def test_parents(self):
    for section in frogpilot_menu.SECTIONS:
      for page in section["pages"]:
        check_parents(page["rows"], None)

  def test_stats_order(self):
    titles = [row.get("heading") or row["title"] for row in frogpilot_menu.STATS_ROWS]
    assert titles == ["Distance and Time", "Distance Driven", "Distance Driven This Month", "Distance Driven in Reverse", "Drives", "Time Driven",
                      "Average Speed", "On the Road", "Full Stops", "Time Stopped", "Time With a Car Ahead", "Time With a Turn Signal On",
                      "Full Turns of the Steering Wheel", "Collision Alerts", "With openpilot", "Time openpilot Was Steering",
                      "Time openpilot Controlled the Speed", "Favorite Set Speed", 'Time With "Aggressive" Personality',
                      'Time With "Relaxed" Personality', 'Time With "Standard" Personality', "Engagements", "Disengagements", "Overrides",
                      "Longest Distance Without an Override", "Time Driving Manually", "Highest openpilot Acceleration"]

    grouped = [key for keys in frogpilot_stats.STATS_GROUPS.values() for key in keys]
    assert sorted(grouped) == sorted(key for key, stat in frogpilot_stats.STATS.items() if "kind" in stat)

  def test_stats_texts(self):
    rows = {row["title"]: row for row in frogpilot_menu.STATS_ROWS if "title" in row}

    for meters, text in ((40_074_999, "100%"), (40_075_000, "1.0")):
      assert text in rows["Distance Driven"]["description"]({"FrogPilotMeters": meters}), meters

    for title, is_metric, stats, text in (
      ("Average Speed", False, {}, "--"),
      ("Average Speed", False, {"FrogPilotMeters": 44704, "FrogPilotSeconds": 2000}, "50 mph"),
      ("Distance Driven in Reverse", False, {"ReverseMeters": 1609}, "5,279 feet"),
      ("Distance Driven in Reverse", False, {"ReverseMeters": 1610}, "1 mile"),
      ("Distance Driven in Reverse", True, {"ReverseMeters": 999}, "999 meters"),
      ("Distance Driven in Reverse", True, {"ReverseMeters": 1000}, "1 km"),
      ("Time With a Car Ahead", False, {"LeadTime": 60 * 60, "RoadTrackedTime": 2 * 60 * 60, "TrackedTime": 10 * 60 * 60}, "1 hour (50%)"),
      ("Time With a Turn Signal On", False, {"RoadTrackedTime": 2 * 60 * 60, "TrackedTime": 10 * 60 * 60, "TurnSignalTime": 60 * 60}, "1 hour (50%)"),
    ):
      assert rows[title]["value"](is_metric, stats) == text, (title, stats)

    for tracked_time, newer in ((14 * 60 * 60, False), (14 * 60 * 60 + 1, True)):
      stats = {"RoadTrackedTime": 14 * 60 * 60, "TrackedTime": tracked_time}

      assert ("14 hours" in rows["Full Stops"]["description"](stats)) == newer, tracked_time
