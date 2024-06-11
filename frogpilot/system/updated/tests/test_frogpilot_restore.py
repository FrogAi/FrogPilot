import os
import pytest
import shutil
import subprocess
import sys

from pathlib import Path

from openpilot.common.params import Params
from openpilot.system.hardware import HARDWARE

from openpilot.frogpilot.common import frogpilot_paths
from openpilot.frogpilot.system.updated import frogpilot_restore

check_output = subprocess.check_output

OLD_COMMIT = "a" * 40

OTHER_SLOT_AGNOS_VERSION = "20.8"
RUNNING_AGNOS_VERSION = "20.8-0.9.7"


def write_version(version_dir, agnos_version):
  version_dir.mkdir(exist_ok=True)
  (version_dir / "launch_env.sh").write_text(f'if [ -z "$AGNOS_VERSION" ]; then\n  export AGNOS_VERSION="{agnos_version}"\nfi\n')


class TestFrogPilotRestore:
  @pytest.fixture(autouse=True)
  def device(self, mocker, tmp_path):
    self.switches = []

    self.new_dir = tmp_path / "openpilot"
    self.old_dir = tmp_path / "old_openpilot"
    self.paused_path = tmp_path / "on_backup"
    self.settings_dir = Path(Params().get_param_path())

    mocker.patch.object(HARDWARE, "get_os_version", return_value=RUNNING_AGNOS_VERSION)
    mocker.patch.object(frogpilot_paths, "OLD_OPENPILOT_DIR", str(self.old_dir))
    mocker.patch.object(frogpilot_paths, "OLD_SETTINGS_DIR", str(tmp_path / "old_settings"))
    mocker.patch.object(frogpilot_paths, "UPDATES_PAUSED_PATH", str(self.paused_path))
    mocker.patch.object(frogpilot_restore, "BASEDIR", str(self.new_dir))
    mocker.patch.object(subprocess, "check_output", side_effect=self.run_command)

    # The launcher leaves it set for the error window
    os.environ["AGNOS_VERSION"] = RUNNING_AGNOS_VERSION

    write_version(self.new_dir, RUNNING_AGNOS_VERSION)
    write_version(self.old_dir, OTHER_SLOT_AGNOS_VERSION)

  def get_agnos_version(self, version_dir):
    return (version_dir / "launch_env.sh").read_text().split('"')[3]

  def run_command(self, command, **kwargs):
    if command == ["abctl", "--boot_slot"]:
      return "_a\n"

    if command[:2] == ["abctl", "--set_active"]:
      # The old version never starts on the new AGNOS, even if power is lost right after
      assert self.get_agnos_version(self.new_dir) == RUNNING_AGNOS_VERSION

      self.switches.append(command[2])

      return ["", "No such file or directory\nlun as boot lun\n", "lun as boot lun\n"][len(self.switches) - 1]

    if command[0] == "debugfs":
      return {
        "/dev/disk/by-partlabel/system_a": f"{RUNNING_AGNOS_VERSION}\n",
        "/dev/disk/by-partlabel/system_b": f"{OTHER_SLOT_AGNOS_VERSION}\n",
      }[command[-1]]

    if command[0] == "git":
      return {str(self.old_dir): f"{OLD_COMMIT}\n"}[kwargs["cwd"]]

    return check_output(command, **kwargs)

  def test_available(self):
    for case, available, agnos_version in (
      ("neither slot", False, "10.1"),
      ("other slot", True, OTHER_SLOT_AGNOS_VERSION),
      ("running slot", True, RUNNING_AGNOS_VERSION),
    ):
      write_version(self.old_dir, agnos_version)

      assert frogpilot_restore.is_available() == available, case

    shutil.rmtree(self.old_dir)

    assert not frogpilot_restore.is_available()

  def test_not_built(self):
    subprocess.check_call([sys.executable, "-c", 'import sys; sys.modules["openpilot.common.params"] = None; ' +
                                                 "import openpilot.frogpilot.system.updated.frogpilot_restore"])

  def test_restore(self):
    (self.settings_dir / "IsMetric").write_text("1")
    (self.settings_dir / "OldSetting").write_text("1")

    frogpilot_restore.save_settings(Params())

    (self.settings_dir / "IsMetric").write_text("0")
    (self.settings_dir / "NewSetting").write_text("1")
    (self.settings_dir / "OldSetting").unlink()

    # Its second failed start
    frogpilot_restore.save_settings(Params())

    frogpilot_restore.restore()

    assert self.get_agnos_version(self.new_dir) == OTHER_SLOT_AGNOS_VERSION
    assert self.get_agnos_version(self.old_dir) == RUNNING_AGNOS_VERSION
    assert self.paused_path.read_text() == OLD_COMMIT
    assert self.switches == ["1", "1", "1"]
    assert {path.name: path.read_text() for path in self.settings_dir.iterdir()} == {"IsMetric": "1", "OldSetting": "1"}

  def test_running_agnos(self):
    write_version(self.old_dir, RUNNING_AGNOS_VERSION)

    frogpilot_restore.restore()

    assert not self.switches
