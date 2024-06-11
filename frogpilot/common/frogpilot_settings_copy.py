import json
import subprocess

from openpilot.common.params import Params

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_variables

COPIED_KEYS = [*frogpilot_variables.SETTINGS, "AlwaysOnDM", "AMapKey1", "AutomaticUpdates", "CarParamsPersistent", "CompletedTrainingVersion",
               "DisengageOnAccelerator", "FrogPilotStats", "GithubSshKeys", "GithubUsername", "GsmApn", "GsmMetered", "GsmRoaming", "HasAcceptedTerms",
               "InitialCruiseSpeedKph", "IsLdwEnabled", "IsMetric", "LanguageSetting", "LongitudinalPersonality", "MapboxPublicKey", "MapboxSecretKey",
               "NavSettingLeftSide", "NavSettingTime24h", "OpenpilotEnabledToggle", "RecordFront", "SecOCKey", "SecOCKeys", "SeenDescriptions",
               "SshEnabled", "TuningLevel", "TuningLevelConfirmed", "WeatherToken"]


def copy_key(key, source, destination):
  value = source.get(key)

  # Someone who said no to sharing is asked again after a reinstall
  if value is None or (key == "ShareFrogPilotData" and value == b"0"):
    destination.remove(key)
  elif value != destination.get(key):
    destination.put(key, value)


def erase():
  copy_dir = frogpilot_paths.settings_copy_dir()

  # comma's SecOCKey file beside the copy stays
  subprocess.check_call(f"rm -rf {copy_dir}/.tmp_* {Params(copy_dir).get_param_path()}", shell=True)


def sync(params):
  params_copy = Params(frogpilot_paths.settings_copy_dir())

  # An older version's backup holds 0 for an empty one
  for key in ("FrogPilotStats", "SecOCKeys"):
    for store in (params, params_copy):
      if store.get(key) == b"0":
        store.remove(key)

  copied_settings = set(json.loads(params_copy.get("CopiedSettings") or "[]"))

  for key in COPIED_KEYS:
    # A reinstall or another version's start took it. One that's new here starts fresh, whatever an older version left in the copy
    if params.get(key) is None and (key in copied_settings or not copied_settings):
      copy_key(key, params_copy, params)
    else:
      copy_key(key, params, params_copy)

  if not copied_settings.issuperset(COPIED_KEYS):
    params_copy.put("CopiedSettings", json.dumps(sorted(copied_settings.union(COPIED_KEYS))))


def update(params, params_copy):
  for key in COPIED_KEYS:
    copy_key(key, params, params_copy)
