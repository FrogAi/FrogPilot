import json

from types import SimpleNamespace


class FrogPilotTogglesReader:
  def __init__(self, sm):
    self.toggles_json = ""

    self.frogpilot_toggles = None

    self.sm = sm

  def update(self):
    if self.sm.updated["frogpilotToggles"] and self.sm["frogpilotToggles"].toggles != self.toggles_json:
      self.toggles_json = self.sm["frogpilotToggles"].toggles

      self.frogpilot_toggles = SimpleNamespace(**json.loads(self.toggles_json))

    return self.frogpilot_toggles
