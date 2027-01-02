import os
import runpy
import tempfile

from pathlib import Path

from openpilot.common import swaglog, text_window
from openpilot.common.hardware.hw import Paths
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.common.version import BuildMetadata
from openpilot.system.manager import helpers, manager
from openpilot.system.manager.process_config import managed_processes

from openpilot.frogpilot.common import frogpilot_crash_reports, frogpilot_paths, frogpilot_variables


class TestManager(OpenpilotTestCase):
  def test_crash(self, mocker):
    mocker.patch.object(manager, "manager_cleanup")
    mocker.patch.object(manager, "manager_init")
    mocker.patch.object(manager, "manager_thread", side_effect=RuntimeError)
    mocker.patch.object(manager, "signal")
    save_exception = mocker.patch.object(frogpilot_crash_reports, "save_exception")

    manager.main()

    save_exception.assert_called_once_with("manager")

  def test_dongle_id(self, mocker):
    read = []

    params = Params()

    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog", side_effect=lambda: read.append(params.get("DongleId")))

    for dongle_id, expected in (("0123456789abcdef", "0123456789abcdef"), ("0123456789abcdeg", manager.UNREGISTERED_DONGLE_ID)):
      params.put("DongleId", dongle_id, block=True)

      manager.manager_init()

      assert read.pop() == expected, dongle_id

  def test_failed_start(self, mocker):
    mocker.patch.object(frogpilot_crash_reports, "should_report", return_value=True)
    mocker.patch.object(helpers, "save_bootlog", side_effect=RuntimeError)
    mocker.patch.object(helpers, "unblock_stdout")
    mocker.patch.object(swaglog, "add_file_handler")

    reports_dir = Path(frogpilot_paths.crash_reports_dir())

    for broken_disk in (False, True):
      with self.subTest(broken_disk=broken_disk):
        start_sending = mocker.patch.object(frogpilot_crash_reports, "start_sending")
        window = mocker.patch.object(text_window, "TextWindow")

        if broken_disk:
          reports_dir.write_text("")

        with self.assertRaises(RuntimeError):
          runpy.run_path(manager.__file__, run_name="__main__")

        assert window.call_args.args[0].startswith("Manager failed to start")
        start_sending.assert_called_once_with()

        if not broken_disk:
          report, = reports_dir.iterdir()

          assert '"process": "manager"' in report.read_text()

          os.remove(report)
          reports_dir.rmdir()

  def test_failed_update(self, mocker):
    staging_dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    mocker.patch.object(frogpilot_paths, "OLD_OPENPILOT_DIR", str(staging_dir))
    mocker.patch.object(frogpilot_paths, "OLD_SETTINGS_DIR", str(staging_dir / "old_settings"))
    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    (staging_dir / "old_settings.tmp").mkdir()
    Path(Params().get_param_path("OldSetting")).write_text("1")

    for _ in range(2):
      manager.manager_init()

    assert (staging_dir / "old_settings/OldSetting").read_text() == "1"

  def test_konik_dongle_id(self, mocker):
    text_log = Path(Paths.swaglog_root()) / "swaglog.0000000000"
    text_log.parent.mkdir()
    text_log.touch()

    params = Params()
    params.put("AthenadUploadQueue", [], block=True)

    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    for dongle_id, expected in (("0123456789abcdef", "0123456789abcdef"), ("fedcba9876543210", None)):
      params.put("DongleId", dongle_id, block=True)
      Path(params.get_param_path("KonikDongleId")).write_text("fedcba9876543210")

      manager.manager_init()

      assert (params.get("AthenadUploadQueue") is None) == (expected is None), dongle_id
      assert params.get("DongleId") == expected, dongle_id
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

      assert params.get("PickedCar") == expected, saved

  def test_refused_device(self, mocker):
    names = {"manage_athenad", "mapsd", "navd", "uploader"}

    params = Params()
    params.put("DongleId", manager.UNREGISTERED_DONGLE_ID, block=True)
    params.put_bool("DoShutdown", True, block=True)
    params.put_bool("NavigationEnabled", True, block=True)

    lock = Path(Paths.log_root()) / "00000000--0123456789--0" / "rlog.lock"
    lock.parent.mkdir()
    lock.touch()

    mocker.patch.object(manager, "atomic_write")
    mocker.patch.object(manager, "messaging")
    starts = {name: mocker.patch.object(managed_processes[name], "start") for name in names}

    os.environ["BLOCK"] = ",".join(managed_processes.keys() - names)

    manager.manager_thread()

    assert not lock.exists()

    for name, start in starts.items():
      assert not start.called, name

  def test_reinstall(self, mocker):
    params = Params()
    params.put("FrogPilotStats", {"FrogPilotDrives": 3}, block=True)
    params.put_bool("IsMetric", True, block=True)
    params.put_bool("LockDoors", False, block=True)
    params.put_bool("ShareFrogPilotData", True, block=True)

    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    manager.manager_init()

    params.clear_all()
    params.put_bool("IsMetric", False, block=True)  # by another openpilot

    manager.manager_init()

    assert params.get("FrogPilotStats") == {"FrogPilotDrives": 3}
    assert params.get("IsMetric") is False
    assert params.get("LockDoors") is False
    assert params.get("ShareFrogPilotData") is True

  def test_release_branch_restart(self, mocker):
    params = Params()
    params.put_bool("AlphaLongitudinalEnabled", True, block=True)

    mocker.patch.object(BuildMetadata, "release_channel", True)
    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    manager.manager_init()

    assert params.get_bool("AlphaLongitudinalEnabled")

  def test_share_data_notice(self, mocker):
    this_branch = manager.get_build_metadata().channel

    page_closed = ["TuningLevel", frogpilot_variables.SHARE_DATA_NOTICE_NAME]

    params = Params()

    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    for last_branch, share_data, expected in ((this_branch, False, page_closed), ("FrogPilot-Staging", True, page_closed),
                                              ("FrogPilot-Staging", False, ["TuningLevel"])):
      params.put("GitBranch", last_branch, block=True)
      params.put("SeenDescriptions", page_closed, block=True)
      params.put_bool("ShareFrogPilotData", share_data, block=True)

      manager.manager_init()

      assert params.get("SeenDescriptions") == expected, (last_branch, share_data)
