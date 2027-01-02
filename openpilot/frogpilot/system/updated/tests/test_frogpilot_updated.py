import datetime
import os
import signal
import subprocess
import tempfile
import time

import openpilot.cereal.messaging as messaging

from pathlib import Path

from openpilot.common.hardware.comma.agnos import FrogPilotUnsupportedManifestError
from openpilot.common.params import ParamKeyFlag, Params
from openpilot.common.test import Mocker, OpenpilotTestCase
from openpilot.system.updated import updated

from openpilot.frogpilot.common import frogpilot_paths


class TestConnectivityChecks(OpenpilotTestCase):
  def test_offline(self):
    params = Params()
    params.put("RouteCount", 1000, block=True)
    params.put("UptimeOnroad", 1000.0 * 60 * 60, block=True)

    updated.Updater().set_params(False, 1, None)

    assert params.get("Offroad_ConnectivityNeeded") is None
    assert params.get("Offroad_ConnectivityNeededPrompt") is None


class TestFrogPilotUpdated(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.params = Params()

    self.pm = messaging.PubMaster(["deviceState", "pandaStates"])

    staging_dir = self.enterContext(tempfile.TemporaryDirectory())

    mocker = Mocker(self.addCleanup)

    mocker.patch.object(frogpilot_paths, "UPDATES_PAUSED_PATH", os.path.join(staging_dir, "on_backup"))
    mocker.patch.object(os, "setpgrp")
    mocker.patch.object(signal, "signal")
    mocker.patch.object(updated, "LOCK_FILE", os.path.join(staging_dir, "lock"))
    mocker.patch.object(updated, "OVERLAY_INIT", Path(staging_dir, "overlay_init"))
    mocker.patch.object(updated, "STAGING_ROOT", staging_dir)
    mocker.patch.object(updated, "init_overlay")
    mocker.patch.object(updated, "set_consistent_flag")
    mocker.patch.object(updated, "system_time_valid", return_value=True)
    mocker.patch.object(updated.Updater, "set_params", side_effect=self.save_results)

    self.check_for_update = mocker.patch.object(updated.Updater, "check_for_update")
    self.clock = mocker.patch.object(time, "monotonic", return_value=1000.0)
    self.fetch_update = mocker.patch.object(updated.Updater, "fetch_update")
    self.git = mocker.patch.object(updated, "run")

    self.wait_helper = updated.WaitTimeHelper()
    mocker.patch.object(self.wait_helper.ready_event, "wait", self.wait)
    mocker.patch.object(updated, "WaitTimeHelper", return_value=self.wait_helper)

  def run_updater(self, automatic=True, branch="FrogPilot", check_error=None, commit="a" * 40, days_since_fetch=0, lock_doors_pending=False, metered=False,
                  minutes=2, ready=True, tap="", **state):
    self.params.clear_all(ParamKeyFlag.CLEAR_ON_MANAGER_START)
    self.params.put("GitBranch", branch, block=True)
    self.params.put("UpdaterLastFetchTime", datetime.datetime.now(datetime.UTC).replace(tzinfo=None) - datetime.timedelta(days=days_since_fetch), block=True)
    self.params.put_bool("AutomaticUpdates", automatic, block=True)
    self.params.put_bool("LockDoorsPending", lock_doors_pending, block=True)
    self.params.put_bool("NetworkMetered", metered, block=True)

    self.check_for_update.reset_mock()
    self.check_for_update.side_effect = [check_error, check_error, KeyboardInterrupt]
    self.fetch_update.reset_mock()
    self.git.return_value = commit

    self.ready = ready

    self.end_time = self.clock.return_value + minutes * 60

    self.tap = tap

    self.state = state

    # The manager stops the updater with a SIGINT
    with self.assertRaises(KeyboardInterrupt):
      updated.main()

  def save_results(self, *args):
    self.params.put_bool("UpdateAvailable", self.ready, block=True)

    self.tap_download("saving")

  def send_state(self, brightness=0, ignition="", silent="", started=False):
    device_state = messaging.new_message("deviceState")
    device_state.deviceState.screenBrightnessPercent = brightness
    device_state.deviceState.started = started

    panda_states = messaging.new_message("pandaStates", 1)

    if ignition:
      setattr(panda_states.pandaStates[0], ignition, True)

    for service, msg in (("deviceState", device_state), ("pandaStates", panda_states)):
      if service != silent or not self.check_for_update.called:
        self.pm.send(service, msg)

  def tap_download(self, moment):
    if self.tap == moment and self.check_for_update.called:
      self.tap = ""

      self.wait_helper.update_now(signal.SIGHUP, None)

  def wait(self, timeout):
    self.clock.return_value += timeout

    if self.clock.return_value > self.end_time:
      raise KeyboardInterrupt

    self.send_state(**self.state)
    self.tap_download("waiting")

    return self.wait_helper.ready_event.is_set()

  def test_download(self):
    for case, downloads, state in (
      ("metered", False, {"metered": True}),
      ("metered, old download", True, {"days_since_fetch": 4, "metered": True}),
      ("switch off", False, {"automatic": False}),
      ("test branch, switch off", True, {"automatic": False, "branch": "FrogPilot-Testing"}),
    ):
      self.run_updater(ready=False, **state)

      assert self.check_for_update.called, case
      assert self.fetch_update.called == downloads, case

  def test_download_button(self):
    for moment in ("saving", "waiting"):
      self.run_updater(automatic=False, metered=True, tap=moment)

      assert self.fetch_update.called, moment

  def test_held_back(self):
    for case, state in (
      ("driving", {"started": True}),
      ("failed check", {"check_error": subprocess.CalledProcessError(128, "git")}),
      ("ignitionCan", {"ignition": "ignitionCan"}),
      ("ignitionLine", {"ignition": "ignitionLine"}),
      ("lock doors pending", {"lock_doors_pending": True}),
      ("no deviceState", {"silent": "deviceState"}),
      ("no download", {"ready": False}),
      ("no pandaStates", {"silent": "pandaStates"}),
      ("screen on", {"brightness": 1}),
      ("switch off", {"automatic": False}),
    ):
      self.run_updater(**state)

      assert self.check_for_update.called, case
      assert not self.params.get_bool("DoReboot"), case

  def test_next_check(self):
    self.run_updater(brightness=1, minutes=92)

    assert self.check_for_update.call_count == 2

  def test_paused(self):
    Path(frogpilot_paths.UPDATES_PAUSED_PATH).write_text("a" * 40)

    for case, downloads, commit in (("another version", True, "b" * 40), ("restored version", False, "a" * 40)):
      self.params.put("GitCommit", commit, block=True)

      self.run_updater()

      assert self.fetch_update.called == downloads, case

  def test_restart(self):
    for case, restarts, commit in (("first try", True, "a" * 40), ("second try", False, "a" * 40), ("newer version", True, "b" * 40)):
      self.run_updater(commit=commit)

      assert self.params.get_bool("DoReboot") == restarts, case


class TestUnsupportedBranch(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.params = Params()
    self.params.put("UpdaterTargetBranch", "FrogPilot-Testing", block=True)

    mocker = Mocker(self.addCleanup)

    mocker.patch.object(updated, "AGNOS", True)
    mocker.patch.object(updated, "run", return_value="FrogPilot\n")
    mocker.patch.object(updated, "set_consistent_flag")

    self.finalize_update = mocker.patch.object(updated, "finalize_update")
    self.handle_agnos_update = mocker.patch.object(updated, "handle_agnos_update")

  def test_other_failure(self):
    self.handle_agnos_update.side_effect = AssertionError

    with self.assertRaises(AssertionError):
      updated.Updater().fetch_update()

    assert self.params.get("Offroad_BranchUnsupported") is None
    assert self.params.get("UpdaterTargetBranch") == "FrogPilot-Testing"

  def test_refused(self):
    self.handle_agnos_update.side_effect = FrogPilotUnsupportedManifestError

    updater = updated.Updater()
    updater.fetch_update()

    assert not self.finalize_update.called
    assert self.params.get("Offroad_BranchUnsupported")["extra"] == "FrogPilot-Testing"
    assert updater.target_branch == "FrogPilot"

  def test_supported(self):
    updated.Updater().fetch_update()

    assert self.finalize_update.called
    assert self.params.get("Offroad_BranchUnsupported") is None
    assert self.params.get("UpdaterTargetBranch") == "FrogPilot-Testing"
