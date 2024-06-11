import time

import cereal.messaging as messaging

from pathlib import Path

from openpilot.system.version import AUTOMATIC_UPDATE_BRANCHES

from openpilot.frogpilot.common import frogpilot_paths

RESTART_CHECK_DELAY = 5.  # s, as long as openpilot itself waits for a missing deviceState or panda


def is_automatic(params):
  paused_path = Path(frogpilot_paths.UPDATES_PAUSED_PATH)
  if paused_path.is_file() and paused_path.read_text() == params.get("GitCommit", encoding="utf8"):
    return False

  return params.get("GitBranch", encoding="utf8") in AUTOMATIC_UPDATE_BRANCHES or params.get_bool("AutomaticUpdates")


def is_idle(sm):
  if not sm.all_alive() or sm["deviceState"].screenBrightnessPercent > 0 or sm["deviceState"].started:
    return False

  return not any(ps.ignitionCan or ps.ignitionLine for ps in sm["pandaStates"])


def wait_to_restart(commit, params, wait_helper, wait_time):
  sm = messaging.SubMaster(["deviceState", "pandaStates"])

  end_time = time.monotonic() + wait_time
  while not wait_helper.ready_event.wait(RESTART_CHECK_DELAY) and time.monotonic() < end_time:
    sm.update(0)

    # The launcher can decline an update, so each one gets a single try
    if is_idle(sm) and params.get("AutomaticUpdateCommit", encoding="utf8") != commit and not params.get_bool("LockDoorsPending") and is_automatic(params):
      params.put("AutomaticUpdateCommit", commit)
      params.put_bool("DoReboot", True)
