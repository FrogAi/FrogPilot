import os
import pytest
import runpy

import cereal.messaging as messaging

from pathlib import Path

from openpilot.common import swaglog, text_window
from openpilot.common.params import Params
from openpilot.system.hardware.hw import Paths
from openpilot.system.manager import helpers, manager, process
from openpilot.system.manager.process_config import managed_processes
from openpilot.system.version import BuildMetadata

from openpilot.frogpilot.common import frogpilot_crash_reports, frogpilot_paths, frogpilot_variables


class TestManager:
  def test_cameras_start_fresh(self, mocker):
    mocker.patch.object(manager, "ensure_running")
    stop = mocker.patch.object(process.ManagerProcess, "stop", autospec=True)

    drives = iter([False, True, True, False, True])
    stopped = []

    def update(sm, timeout):
      stopped.append([call.args[0].name for call in stop.call_args_list])
      stop.reset_mock()

      msg = messaging.new_message("deviceState")
      msg.deviceState.started = next(drives)

      sm.update_msgs(0., [msg.as_reader()])

    mocker.patch.object(messaging.SubMaster, "update", autospec=True, side_effect=update)

    with pytest.raises(StopIteration):
      manager.manager_thread()

    cameras = ["dmonitoringmodeld", "camerad"]
    assert stopped == [[], [], cameras, [], [], cameras]

  def test_crash(self, mocker):
    mocker.patch.object(manager, "manager_cleanup")
    mocker.patch.object(manager, "manager_init")
    mocker.patch.object(manager, "manager_thread", side_effect=RuntimeError)
    mocker.patch.object(manager, "signal")
    save_exception = mocker.patch.object(frogpilot_crash_reports, "save_exception")

    manager.main()

    save_exception.assert_called_once_with("manager")

  @pytest.mark.parametrize("dongle_id,expected", [
    ("0123456789abcdef", "0123456789abcdef"),
    ("0123456789abcdeg", manager.UNREGISTERED_DONGLE_ID),
  ])
  def test_dongle_id(self, mocker, dongle_id, expected):
    read = []

    params = Params()
    params.put("DongleId", dongle_id)

    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog", side_effect=lambda: read.append(params.get("DongleId", encoding="utf8")))

    manager.manager_init()

    assert read == [expected]

  @pytest.mark.parametrize("broken_disk", [False, True])
  def test_failed_start(self, mocker, broken_disk):
    mocker.patch.object(frogpilot_crash_reports, "should_report", return_value=True)
    mocker.patch.object(helpers, "save_bootlog", side_effect=RuntimeError)
    mocker.patch.object(helpers, "unblock_stdout")
    mocker.patch.object(swaglog, "add_file_handler")
    start_sending = mocker.patch.object(frogpilot_crash_reports, "start_sending")
    window = mocker.patch.object(text_window, "TextWindow")

    reports_dir = Path(frogpilot_paths.crash_reports_dir())

    if broken_disk:
      reports_dir.parent.mkdir(exist_ok=True, parents=True)
      reports_dir.write_text("")

    with pytest.raises(RuntimeError):
      runpy.run_path(manager.__file__, run_name="__main__")

    assert window.call_args.args[0].startswith("Manager failed to start")
    start_sending.assert_called_once_with()

    if not broken_disk:
      report, = reports_dir.iterdir()

      assert '"process": "manager"' in report.read_text()

  def test_konik_dongle_id(self, mocker):
    text_log = Path(Paths.swaglog_root()) / "swaglog.0000000000"
    text_log.parent.mkdir(exist_ok=True, parents=True)
    text_log.touch()

    params = Params()
    params.put("AthenadUploadQueue", "[]")

    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    for dongle_id, expected in (("0123456789abcdef", "0123456789abcdef"), ("fedcba9876543210", None)):
      params.put("DongleId", dongle_id)
      Path(params.get_param_path("KonikDongleId")).write_text("fedcba9876543210")

      manager.manager_init()

      assert (params.get("AthenadUploadQueue") is None) == (expected is None), dongle_id
      assert params.get("DongleId", encoding="utf8") == expected, dongle_id
      assert text_log.exists() == (expected is not None), dongle_id

  def test_picked_car(self, mocker):
    params = Params()

    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    for saved, expected in (({"CarModel": "TOYOTA_PRIUS", "CarModelName": ""}, None),  # recognized, not picked
                            ({"CarModel": "TOYOTA_PRIUS", "CarModelName": "0"}, None),
                            ({"CarModel": "TOYOTA_PRIUS", "CarModelName": "Toyota Prius 2016"}, {"name": "Toyota Prius 2016", "platform": "TOYOTA_PRIUS"})):
      for key, value in saved.items():
        Path(params.get_param_path(key)).write_text(value)

      manager.manager_init()

      assert frogpilot_variables.get_param(params, "PickedCar") == expected, saved

  def test_refused_device(self, mocker):
    names = {"manage_athenad", "navd", "uploader"}

    params = Params()
    params.put("DongleId", manager.UNREGISTERED_DONGLE_ID)
    params.put_bool("DoShutdown", True)

    lock = Path(Paths.log_root()) / "00000000--0123456789--0" / "rlog.lock"
    lock.parent.mkdir(parents=True)
    lock.touch()

    mocker.patch.dict(os.environ, {"BLOCK": ",".join(managed_processes.keys() - names)})
    mocker.patch.object(manager, "atomic_write_in_dir")
    mocker.patch.object(manager, "messaging")
    starts = {name: mocker.patch.object(managed_processes[name], "start") for name in names}

    manager.manager_thread()

    assert not lock.exists()

    for name, start in starts.items():
      assert not start.called, name

  def test_reinstall(self, mocker):
    Params(frogpilot_paths.settings_copy_dir()).put_bool("ReverseCruise", True)

    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    manager.manager_init()

    assert Params().get_bool("ReverseCruise")

  def test_release_branch_restart(self, mocker):
    params = Params()
    params.put_bool("ExperimentalLongitudinalEnabled", True)

    mocker.patch.object(BuildMetadata, "release_channel", True)
    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    manager.manager_init()

    assert params.get_bool("ExperimentalLongitudinalEnabled")

  def test_share_data_unanswered(self, mocker):
    mocker.patch.object(manager, "save_bootlog")

    manager.manager_init()

    assert frogpilot_variables.compute_toggles(Params())["share_frogpilot_data"] is None

  @pytest.mark.parametrize("erase, username", [
    (False, b"new"),
    (True, None),
  ])
  def test_uninstall(self, mocker, erase, username):
    usernames = []

    params = Params()
    params.put("GithubUsername", "new")
    params.put_bool("DoUninstall", True)
    params.put_bool("EraseSettingsCopy", erase)

    Params(frogpilot_paths.settings_copy_dir()).put("GithubUsername", "old")

    mocker.patch.object(manager, "HARDWARE").uninstall = lambda: usernames.append(Params(frogpilot_paths.settings_copy_dir()).get("GithubUsername"))
    mocker.patch.object(manager, "manager_cleanup")
    mocker.patch.object(manager, "manager_init")
    mocker.patch.object(manager, "manager_thread")
    mocker.patch.object(manager, "signal")
    mocker.patch.object(manager.frogpilot_helpers, "set_boot_logo")

    manager.main()

    assert usernames == [username]
