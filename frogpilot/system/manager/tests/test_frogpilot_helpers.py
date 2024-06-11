import pytest
import shutil
import tempfile

from pathlib import Path

from openpilot.common.params import Params
from openpilot.system.manager import manager

from openpilot.frogpilot.common import frogpilot_paths
from openpilot.frogpilot.system.manager import frogpilot_helpers

FROGPILOT_LOGO = Path(frogpilot_paths.FROGPILOT_BOOT_LOGO_PATH).read_bytes()
STOCK_LOGO = Path(frogpilot_paths.STOCK_BOOT_LOGO_PATH).read_bytes()


@pytest.fixture
def device(mocker):
  with tempfile.TemporaryDirectory() as directory:
    fake_device = Device(Path(directory) / "bg.png")

    mocker.patch.object(frogpilot_helpers, "PC", False)
    mocker.patch.object(frogpilot_helpers, "run_cmd", side_effect=fake_device.run_cmd)
    mocker.patch.object(frogpilot_paths, "BOOT_LOGO_PATH", fake_device.logo_path)

    yield fake_device


class Device:
  def __init__(self, logo_path):
    self.mount_options = "ro,relatime"

    self.logo_path = logo_path
    self.logo_path.write_bytes(STOCK_LOGO)

  def logo(self):
    # A name, because pytest takes minutes to print how two pictures differ
    return {FROGPILOT_LOGO: "FrogPilot", STOCK_LOGO: "stock"}.get(self.logo_path.read_bytes())

  def run_cmd(self, command):
    match command:
      case ["findmnt", "-no", "OPTIONS", "/"]:
        return self.mount_options
      case ["sudo", "cp", source, destination] if self.mount_options.startswith("rw"):
        shutil.copyfile(source, destination)
      case ["sudo", "mount", "-o", options, "/"] if options.startswith("remount,"):
        self.mount_options = options.removeprefix("remount,")


class TestBootLogo:
  def test_already_set(self, device, mocker):
    run_cmd = mocker.patch.object(frogpilot_helpers, "run_cmd")

    device.logo_path.write_bytes(FROGPILOT_LOGO)

    frogpilot_helpers.set_boot_logo(frogpilot_paths.FROGPILOT_BOOT_LOGO_PATH)

    assert run_cmd.call_count == 0

  def test_failed_copy(self, device, mocker):
    mocker.patch.object(shutil, "copyfile", side_effect=OSError)

    with pytest.raises(OSError):
      frogpilot_helpers.set_boot_logo(frogpilot_paths.FROGPILOT_BOOT_LOGO_PATH)

    assert device.mount_options == "ro,relatime"

  def test_start(self, device, mocker):
    mocker.patch.object(manager, "managed_processes", {})
    mocker.patch.object(manager, "register", return_value=manager.UNREGISTERED_DONGLE_ID)
    mocker.patch.object(manager, "save_bootlog")

    manager.manager_init()

    assert device.logo() == "FrogPilot"
    assert device.mount_options == "ro,relatime"

  def test_uninstall(self, device, mocker):
    logos = []

    mocker.patch.object(manager, "HARDWARE", mocker.Mock(uninstall=lambda: logos.append(device.logo())))
    mocker.patch.object(manager, "manager_init")
    mocker.patch.object(manager, "manager_thread")
    mocker.patch.object(manager, "signal")

    device.logo_path.write_bytes(FROGPILOT_LOGO)

    Params().put_bool("DoUninstall", True)

    manager.main()

    assert logos == ["stock"]
