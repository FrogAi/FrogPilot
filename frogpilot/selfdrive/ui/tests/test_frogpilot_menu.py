import json

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_variables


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


class TestFrogPilotMenu:
  def test_parents(self):
    with open(frogpilot_paths.FROGPILOT_MENU_PATH) as f:
      sections = json.load(f)

    for section in sections:
      for page in section["pages"]:
        check_parents(page["rows"], None)
