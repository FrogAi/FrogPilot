#!/usr/bin/env python3

import dataclasses
import os
import signal
import time
import unittest
from pathlib import Path

from openpilot.cereal import log
from opendbc.car.structs import car
from openpilot.common.test import OpenpilotTestCase
from openpilot.common.params import Params
from openpilot.common.version import RELEASE_BRANCHES
import openpilot.system.manager.manager as manager
from openpilot.system.manager import process
from openpilot.system.manager.process_config import managed_processes, procs
from openpilot.common.hardware import HARDWARE

os.environ['FAKEUPLOAD'] = "1"


class TestManager(OpenpilotTestCase):
  def setup_method(self):
    HARDWARE.set_power_save(False)

    # ensure clean CarParams
    params = Params()
    params.clear_all()

  def teardown_method(self):
    manager.manager_cleanup()

  def test_duplicate_procs(self):
    assert len(procs) == len(managed_processes), "Duplicate process names"

  def test_set_params_with_default_value(self):
    params = Params()
    params.clear_all()

    os.environ['PREPAREONLY'] = '1'
    manager.main()
    for k in params.all_keys():
      default_value = params.get_default_value(k)
      if default_value is not None:
        assert params.get(k) == default_value
    assert params.get("OpenpilotEnabledToggle")
    assert params.get("RouteCount") == 0

  def test_unknown_personality_goes_back_to_default(self):
    params = Params()
    for saved, kept in ((4, False), (0, True), (2, True)):
      params.put("LongitudinalPersonality", saved, block=True)
      os.environ['PREPAREONLY'] = '1'
      manager.main()
      assert params.get("LongitudinalPersonality") == (saved if kept else params.get_default_value("LongitudinalPersonality"))

  def test_ignition_restarts_offroad_dmonitoringd(self, mocker):
    params = Params()
    params.put_bool("IsDriverViewEnabled", True, block=True)
    dmonitoringd = managed_processes["dmonitoringd"]
    mocker.patch.object(dmonitoringd, "enabled", True)
    mocker.patch.object(dmonitoringd, "launcher", lambda *_: signal.pause())
    os.environ["BLOCK"] = ",".join(managed_processes.keys() - {"dmonitoringd"})

    # started, ignition, with the preview open throughout: car turns on, goes onroad, cycles offroad and back, then ignition drops out for a moment
    states = [(False, True), (True, True), (False, True), (True, True), (True, False), (True, True)]
    device_state = log.DeviceState.new_message()
    panda_state = log.PandaState.new_message(pandaType="tres")
    msgs = {"carParams": car.CarParams.new_message(), "deviceState": device_state, "pandaStates": [panda_state]}
    pids = []

    def update(_):
      pids.append(dmonitoringd.get_process_state_msg().pid)
      if states:
        device_state.started, panda_state.ignitionLine = states.pop(0)
      else:
        params.put_bool("DoShutdown", True, block=True)

    sm = mocker.patch.object(manager, "messaging").SubMaster.return_value
    sm.__getitem__.side_effect = msgs.get
    sm.update = update
    manager.manager_thread()

    preview_pid, *drive_pids = pids
    assert preview_pid not in drive_pids
    assert len(set(drive_pids)) == 1
    assert drive_pids[0] != 0

  def test_release_turns_off_navigation(self, mocker):
    params = Params()
    params.put_bool("NavigationEnabled", True, block=True)
    release = dataclasses.replace(manager.get_build_metadata(), channel=RELEASE_BRANCHES[0])
    mocker.patch.object(manager, "get_build_metadata", return_value=release)

    os.environ['PREPAREONLY'] = '1'
    manager.main()
    assert not params.get_bool("NavigationEnabled")

  def test_ui_restarts_after_crash(self, mocker):
    ui = managed_processes["ui"]
    mocker.patch.object(ui, "launcher", lambda *_: signal.pause())

    def ensure_running():
      manager.ensure_running({"ui": ui}.values(), False, Params(), car.CarParams.new_message())

    def crash(ran_for):
      assert ui.proc is not None
      ui.start_time -= ran_for
      ui.proc.kill()
      ui.proc.join()
      ensure_running()

    ensure_running()
    crash(ran_for=process.MIN_RESTART_INTERVAL)
    assert ui.get_process_state_msg().running

    # crashing right after a restart
    crash(ran_for=0)
    state = ui.get_process_state_msg()
    assert not state.running and state.shouldBeRunning

    ui.start_time -= process.MIN_RESTART_INTERVAL
    ensure_running()
    assert ui.get_process_state_msg().running

  def test_processes_can_be_killed_for_memory(self, mocker):
    mocker.patch.object(process, "AGNOS", True)
    mocker.patch.object(process.importlib, "import_module").return_value.main = signal.pause

    # raising it is all that's allowed here, and AGNOS's is lower
    score = Path("/proc/self/oom_score_adj")
    before = score.read_text()
    self.addCleanup(score.write_text, before)
    score.write_text("100")

    for proc in (process.NativeProcess("native", ".", ["sleep", "60"], None), process.PythonProcess("python", "python", None)):
      proc.start()
      self.addCleanup(proc.stop, sig=signal.SIGKILL)
      deadline = time.monotonic() + 5
      while (proc_score := int(Path(f"/proc/{proc.get_process_state_msg().pid}/oom_score_adj").read_text())) != 0 and time.monotonic() < deadline:
        time.sleep(0.01)
      assert proc_score == 0, proc.name

    assert int(score.read_text()) == 100


if __name__ == "__main__":
  unittest.main()
