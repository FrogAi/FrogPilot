import json

from openpilot.selfdrive.car.values import PLATFORMS

from openpilot.frogpilot.common import frogpilot_paths
from openpilot.frogpilot.selfdrive.ui import frogpilot_car_picks

# comma body, mock, the platforms with no name, and one whose name stands for CHEVROLET_VOLT
UNLISTED_CAR = {"CHEVROLET_VOLT_ASCM", "COMMA_BODY", "HONDA_CIVIC_BOSCH_DIESEL", "HONDA_CRV_EU", "HONDA_CRV_SA", "HONDA_E_ADVANCE",
                "HONDA_ODYSSEY_CHN", "MOCK"}


class TestFrogPilotCarPicks:
  def test_built_list(self):
    with open(frogpilot_paths.CAR_PICKS_PATH) as f:
      assert json.load(f) == frogpilot_car_picks.get_car_picks()

  def test_car_picks(self):
    picks = {group["name"]: group["options"] for group in frogpilot_car_picks.get_car_picks()}

    listed = {pick["platform"] for options in picks.values() for pick in options}
    assert listed == {platform for platform in PLATFORMS if not platform.endswith("_MODIFIED")} - UNLISTED_CAR

    assert [make for make in picks if make in ("BYD", "Buick", "SEAT", "Skoda", "Subaru")] == ["Buick", "BYD", "SEAT", "Skoda", "Subaru"]
    assert "Ford F-150 Hybrid 2021-23" in [pick["name"] for pick in picks["Ford"]]  # a name that only init adds
