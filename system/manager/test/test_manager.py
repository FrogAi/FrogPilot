import os
import pytest
import signal
import time

from pathlib import Path

from parameterized import parameterized

import cereal.messaging as messaging

from cereal import car, log
from openpilot.common.params import Params
import openpilot.system.manager.manager as manager
import openpilot.system.manager.process as process
from openpilot.system.manager.process import ensure_running
from openpilot.system.manager.process_config import managed_processes
from openpilot.system.hardware import HARDWARE

os.environ['FAKEUPLOAD'] = "1"

MAX_STARTUP_TIME = 3
BLACKLIST_PROCS = ['manage_athenad', 'pandad', 'pigeond']


@pytest.mark.tici
class TestManager:
  def setup_method(self):
    HARDWARE.set_power_save(False)

    # ensure clean CarParams
    params = Params()
    params.clear_all()

  def teardown_method(self):
    manager.manager_cleanup()

  def test_manager_prepare(self):
    os.environ['PREPAREONLY'] = '1'
    manager.main()

  def test_blacklisted_procs(self):
    # TODO: ensure there are blacklisted procs until we have a dedicated test
    assert len(BLACKLIST_PROCS), "No blacklisted procs to test not_run"

  @parameterized.expand([(i,) for i in range(10)])
  def test_startup_time(self, index):
    start = time.monotonic()
    os.environ['PREPAREONLY'] = '1'
    manager.main()
    t = time.monotonic() - start
    assert t < MAX_STARTUP_TIME, f"startup took {t}s, expected <{MAX_STARTUP_TIME}s"

  @pytest.mark.skip("this test is flaky the way it's currently written, should be moved to test_onroad")
  def test_clean_exit(self, subtests):
    """
      Ensure all processes exit cleanly when stopped.
    """
    HARDWARE.set_power_save(False)
    manager.manager_init()

    CP = car.CarParams.new_message()
    procs = ensure_running(managed_processes.values(), True, Params(), CP, not_run=BLACKLIST_PROCS)

    time.sleep(10)

    for p in procs:
      with subtests.test(proc=p.name):
        state = p.get_process_state_msg()
        assert state.running, f"{p.name} not running"
        exit_code = p.stop(retry=False)

        assert p.name not in BLACKLIST_PROCS, f"{p.name} was started"

        assert exit_code is not None, f"{p.name} failed to exit"

        # TODO: interrupted blocking read exits with 1 in cereal. use a more unique return code
        exit_codes = [0, 1]
        if p.sigkill:
          exit_codes = [-signal.SIGKILL]
        assert exit_code in exit_codes, f"{p.name} died with {exit_code}"


class TestManagerInit:
  def test_unknown_personality_goes_back_to_default(self, mocker):
    mocker.patch.object(manager, "managed_processes", {})
    mocker.patch.object(manager, "register", return_value="0123456789abcdef")
    mocker.patch.object(manager, "save_bootlog")
    mocker.patch.object(manager.sentry, "init")

    params = Params()
    for saved, personality in (("0", b"0"), ("2", b"2"), ("3", b"1"), ("4", b"1")):
      params.put("LongitudinalPersonality", saved)
      manager.manager_init()
      assert params.get("LongitudinalPersonality") == personality, saved


class TestManagerThread:
  def test_lockout_outlasts_restart(self, mocker):
    params = Params()

    mocker.patch.object(manager, "ensure_running")
    dmonitoringd = mocker.Mock(get_process_state_msg=log.ManagerState.ProcessState.new_message, proc=None)
    mocker.patch.object(manager, "managed_processes", {"dmonitoringd": dmonitoringd})

    # openpilot restarts with the car on, then the car is turned off and on
    steps = iter([(True, True), (False, True), (True, True), (False, False), (True, True)])
    locked_out = []
    restarts = []

    def update(sm, timeout):
      locked_out.append(params.get_bool("DriverTooDistracted"))
      restarts.append(dmonitoringd.stop.call_count)
      if len(locked_out) == 2:
        params.put_bool("DriverTooDistracted", True)

      started, ignition = next(steps)

      device_state = messaging.new_message("deviceState")
      device_state.deviceState.started = started

      panda_states = messaging.new_message("pandaStates", 1)
      panda_states.pandaStates[0].ignitionLine = ignition
      panda_states.pandaStates[0].pandaType = log.PandaState.PandaType.tres

      sm.update_msgs(0., [device_state.as_reader(), panda_states.as_reader()])

    mocker.patch.object(messaging.SubMaster, "update", autospec=True, side_effect=update)

    with pytest.raises(StopIteration):
      manager.manager_thread()

    assert locked_out == [False, False, True, True, True, False]
    assert restarts == [0, 1, 1, 1, 1, 2]


class TestProcess:
  def test_processes_can_be_killed_for_memory(self, mocker):
    mocker.patch.object(process, "AGNOS", True)
    mocker.patch.object(process.importlib, "import_module").return_value.main = signal.pause

    # raising it is all that's allowed here, and AGNOS's is lower
    score = Path("/proc/self/oom_score_adj")
    before = score.read_text()
    score.write_text("100")

    procs = (process.NativeProcess("native", ".", ["sleep", "60"], None), process.PythonProcess("python", "python", None))
    try:
      for proc in procs:
        proc.start()
        deadline = time.monotonic() + 5
        while (proc_score := int(Path(f"/proc/{proc.get_process_state_msg().pid}/oom_score_adj").read_text())) != 0 and time.monotonic() < deadline:
          time.sleep(0.01)
        assert proc_score == 0, proc.name

      assert int(score.read_text()) == 100
    finally:
      for proc in procs:
        proc.stop(sig=signal.SIGKILL)
      score.write_text(before)

  def test_restarts_after_crash(self, mocker):
    python = process.PythonProcess("python", "python", lambda *_: True, restart_if_crash=True)
    mocker.patch.object(python, "launcher", lambda *_: signal.pause())

    def crash(ran_for):
      python.start_time -= ran_for
      python.proc.kill()
      python.proc.join()
      ensure_running([python], False)

    try:
      ensure_running([python], False)
      crash(ran_for=process.MIN_RESTART_INTERVAL)
      assert python.get_process_state_msg().running

      # crashing right after a restart
      crash(ran_for=0)
      state = python.get_process_state_msg()
      assert not state.running and state.shouldBeRunning

      python.start_time -= process.MIN_RESTART_INTERVAL
      ensure_running([python], False)
      assert python.get_process_state_msg().running
    finally:
      python.stop(sig=signal.SIGKILL)
