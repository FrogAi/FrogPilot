from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.manager.process_config import managed_processes

from openpilot.frogpilot.common import frogpilot_variables


def running(started=False):
  return {name for name, process in managed_processes.items() if process.should_run(started, Params(), car.CarParams.new_message())}


class TestProcessConfig(OpenpilotTestCase):
  def test_lock_doors_pending(self):
    running_before = running()

    Params().put_bool("LockDoorsPending", True, block=True)

    assert running() - running_before == {"camerad", "dmonitoringmodeld"}

  def test_pause_drive_recording(self):
    params = Params()
    params.put_bool("DeviceManagement", False, block=True)

    for started, stopped in ((False, {"logmessaged"}), (True, {"encoderd", "journald", "loggerd", "logmessaged", "proclogd"})):
      params.put_bool("NoLogging", False, block=True)
      running_before = running(started)

      params.put_bool("NoLogging", True, block=True)

      assert running_before - running(started) == stopped, started

  def test_pending_while_checking(self, mocker):
    cameras = [process for process in managed_processes.values() if process.name in ("camerad", "dmonitoringmodeld")]

    pending = iter([False, True])

    params = mocker.Mock()
    params.get_bool.side_effect = lambda key: key == "LockDoorsPending" and next(pending)

    # dmonitoringmodeld can join a camerad that kept running, but never a restarted one
    assert [process.name for process in cameras if process.should_run(False, params, None)] == ["camerad"]

  def test_share_data(self):
    params = Params()
    params.put_bool("ShareFrogPilotData", True, block=True)

    for no_uploads, only_while_driving, shares in ((False, False, True), (True, False, False), (True, True, True)):
      params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)

      assert ("frogpilot_uploader" in running()) == shares, (no_uploads, only_while_driving)

  def test_share_data_testing_branch(self):
    page_closed = [frogpilot_variables.SHARE_DATA_NOTICE_NAME]

    params = Params()

    for answer, branch, seen_descriptions, no_uploads, shares in (
      (None, "FrogPilot-Staging", page_closed, False, False),
      (None, "FrogPilot-Testing", [], False, False),
      (None, "FrogPilot-Testing", page_closed, False, True),
      (False, "FrogPilot-Staging", page_closed, False, False),
      (False, "FrogPilot-Testing", [], False, False),
      (False, "FrogPilot-Testing", page_closed, False, True),
      (False, "FrogPilot-Testing", page_closed, True, False),
      (True, "FrogPilot-Testing", [], False, True),
      (True, "FrogPilot-Testing", page_closed, False, True),
    ):
      if answer is not None:
        params.put_bool("ShareFrogPilotData", answer, block=True)

      params.put("GitBranch", branch, block=True)
      params.put("SeenDescriptions", seen_descriptions, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)

      assert ("frogpilot_uploader" in running()) == shares, (answer, branch, seen_descriptions, no_uploads)
