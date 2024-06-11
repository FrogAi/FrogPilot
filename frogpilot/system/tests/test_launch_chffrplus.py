import json
import os
import pytest
import re
import stat
import subprocess
import sys

from pathlib import Path

from openpilot.common.basedir import BASEDIR

AGNOS_HASH = "a" * 64

BRANCH = "FrogPilot"

NETWORK = "netplan-NM-0b6e1b9c-7a53-4c0e-9d5e-3f1f4c1d2a10-Frog%20Pond.nmconnection"
NEW_NETWORK = "netplan-NM-5d1c7f42-1e0b-4f6b-8a35-9c2b7e6f4d21-Café.nmconnection"
PASSWORD = "ribbit-ribbit"

ABSOLUTE_PATH_PATTERN = re.compile(r"(?<![\w.}!/])/(?=\w)")

AGNOS_ARGUMENTS = "/data/openpilot/system/hardware/tici/agnos.py /data/openpilot/system/hardware/tici/agnos.json"
AGNOS_SCREEN = f"/usr/comma/updater {AGNOS_ARGUMENTS}"
FROGPILOT_SCREEN = f"/data/openpilot/system/hardware/tici/updater {AGNOS_ARGUMENTS}"

# Ends after its first frame, as a program that crashes does
PYRAY = """import sys

BLACK = "black"
WHITE = "white"

drawn = []


def Vector2(x, y):
  return x, y


def begin_drawing():
  pass


def clear_background(color):
  pass


def draw_text_ex(font, text, position, font_size, spacing, tint):
  drawn.append(text)


def end_drawing():
  with open("{root}/calls", "a") as f:
    f.write("end_drawing\\n")

  with open("{root}/message", "w") as f:
    f.write(" ".join(drawn))

  sys.exit(1)


def init_window(width, height, title):
  with open("{root}/calls", "a") as f:
    f.write(f"init_window {{width}} {{height}}\\n")


def load_font_ex(*args):
  pass


def set_target_fps(fps):
  pass
"""


class Device:
  def __init__(self, root, model="comma tizi", soc_id="341", spare_side_whole=True, version="20.8"):
    self.root = root

    self.disk = root / "disk"
    self.generated_networks = root / "run/NetworkManager/only-root-sees-this"
    self.networks = root / "data/etc/NetworkManager/system-connections"
    self.openpilot = root / "data/openpilot"
    self.saved_networks = root / "data/etc/netplan"

    for folder in ("dev/disk/by-partlabel", "tmp"):
      (root / folder).mkdir(parents=True)

    for folder in (self.generated_networks, self.networks, self.saved_networks):
      folder.mkdir(parents=True)

    self.write("AGNOS", "")
    self.write("sys/devices/soc0/soc_id", f"{soc_id}\n")
    self.write("sys/firmware/devicetree/base/model", f"{model}\0")
    self.write("VERSION", f"{version}\n")

    if version != "20.8":
      self.write("usr/bin/weston", "")

    if spare_side_whole:
      self.write("dev/disk/by-partlabel/boot_b", f"boot{AGNOS_HASH}")
    else:
      self.write("dev/disk/by-partlabel/boot_b", "boot")

    for file in ("launch_chffrplus.sh", "launch_env.sh", "system/hardware/tici/agnos.py"):
      self.write(f"data/openpilot/{file}", ABSOLUTE_PATH_PATTERN.sub(f"{root}/", (Path(BASEDIR) / file).read_text()))

    self.write("data/openpilot/prebuilt", "")
    self.write("data/openpilot/pyray.py", PYRAY.format(root=root))
    self.write("data/openpilot/system/hardware/tici/agnos.json", json.dumps([{
      "full_check": False,
      "hash_raw": AGNOS_HASH,
      "name": "boot",
      "size": 4,
    }]))

    for package in ("cereal", "frogpilot", "openpilot"):
      (self.openpilot / package).symlink_to(Path(BASEDIR) / package)

    self.stand_in("bin/abctl", """
      case "$1" in
        --boot_slot) echo _a ;;
        --set_active) echo "active boot lun as boot lun" ;;
      esac
    """)
    self.stand_in("bin/reboot")
    self.stand_in("bin/sleep", f"""
      if [ $(grep -c sleep {root}/calls) = 2 ]; then
        kill 0
      fi
    """)
    self.stand_in("bin/systemctl", f"find {self.saved_networks} -type f -exec install -m 600 -t {root}/run/NetworkManager/system-connections {{}} +")
    self.stand_in("data/openpilot/system/hardware/tici/updater")
    self.stand_in("data/openpilot/system/manager/manager.py")
    self.stand_in("usr/comma/updater")

    self.write("bin/sudo", f"""#!/bin/sh
      mv {self.generated_networks} {root}/run/NetworkManager/system-connections
      trap "mv {root}/run/NetworkManager/system-connections {self.generated_networks}" EXIT
      "$@"
    """)
    self.write("bin/sync", f"#!/bin/sh\ncp -rp {self.networks} {self.disk}\n")
    self.write("bin/tmux", "#!/bin/sh\n")

  def finish_update(self, version, target_branch=BRANCH):
    self.write("data/openpilot/.git/index", "")
    self.write("data/openpilot/.overlay_init", "")

    self.write("data/params/d/UpdaterTargetBranch", target_branch)

    self.write("data/safe_staging/finalized/.overlay_consistent", "")
    self.write("data/safe_staging/finalized/launch_env.sh", f'if [ -z "$AGNOS_VERSION" ]; then export AGNOS_VERSION="{version}"; fi')
    self.stand_in("data/safe_staging/finalized/launch_chffrplus.sh")

    subprocess.check_call(["git", "init", "-q", "-b", BRANCH, self.root / "data/safe_staging/finalized"])

  def launch(self):
    path = f"{self.root}/bin:{os.path.dirname(sys.executable)}:{os.environ['PATH']}"
    subprocess.run(["./launch_chffrplus.sh"], cwd=self.openpilot, env={"PATH": path}, start_new_session=True, timeout=60)

    calls = (self.root / "calls").read_text().replace(f"{self.root}/bin/", "").replace(str(self.root), "")

    return [call.strip() for call in calls.splitlines()]

  def save_network(self, name):
    (self.saved_networks / name).write_text(f"psk={PASSWORD}\n")

  def stand_in(self, path, body=""):
    self.write(path, f'#!/bin/sh\necho "$0 $*" >> {self.root}/calls\n{body}')

  def write(self, path, text):
    (self.root / path).parent.mkdir(exist_ok=True, parents=True)
    (self.root / path).write_text(text)
    (self.root / path).chmod(0o755)


class TestLauncher:
  def test_agnos_update_screen(self, tmp_path):
    device = Device(tmp_path, spare_side_whole=False)

    calls = device.launch()

    assert calls == ["abctl --set_success", "abctl --boot_slot", AGNOS_SCREEN, "sleep 1", AGNOS_SCREEN, "sleep 1"]

  @pytest.mark.parametrize(("model", "soc_id", "name", "screen"), [
    ("comma mici", "341", "comma four", "536 240"),
    ("comma tizi", "348", "comma 3X", "2160 1080")
  ])
  def test_message(self, tmp_path, model, soc_id, name, screen):
    device = Device(tmp_path, model=model, soc_id=soc_id)

    calls = device.launch()

    message = [f"init_window {screen}", "end_drawing", "sleep 1"]
    assert calls == ["abctl --set_success", *message, *message]
    assert name in (tmp_path / "message").read_text()

  def test_other_branch(self, tmp_path):
    device = Device(tmp_path, version="20.8-0.9.7")
    device.finish_update("20.8", target_branch="FrogPilot-Testing")

    calls = device.launch()

    assert calls == ["abctl --set_success", "./manager.py", "sleep 1", "sleep 1"]

  def test_same_agnos(self, tmp_path):
    device = Device(tmp_path, model="comma tici", soc_id="321", version="20.8-0.9.7")

    calls = device.launch()

    assert calls == ["abctl --set_success", "./manager.py", "sleep 1", "sleep 1"]

  def test_update_screen(self, tmp_path):
    device = Device(tmp_path, spare_side_whole=False, version="19.9")

    calls = device.launch()

    assert calls == ["abctl --set_success", "abctl --boot_slot", FROGPILOT_SCREEN, "./manager.py", "sleep 1", "sleep 1"]

  def test_whole_spare_side(self, tmp_path):
    device = Device(tmp_path)

    calls = device.launch()

    assert calls == ["abctl --set_success", "abctl --boot_slot", "abctl --set_active 1", "reboot", "sleep infinity"]


class TestSavedNetworks:
  def test_existing_file(self, tmp_path):
    device = Device(tmp_path, version="20.8-0.9.7")
    device.save_network(NETWORK)
    device.save_network(NEW_NETWORK)
    (device.networks / NETWORK).write_text("already here")
    device.finish_update("10.1")

    device.launch()

    assert (device.disk / NETWORK).read_text() == "already here"
    assert (device.disk / NEW_NETWORK).exists()

  def test_failed_start(self, tmp_path):
    device = Device(tmp_path, version="20.8-0.9.7")
    device.stand_in("bin/systemctl", "exit 1")
    device.finish_update("10.1")

    calls = device.launch()

    assert calls == ["systemctl start NetworkManager", "/data/openpilot/launch_chffrplus.sh"]

  def test_newer_agnos(self, tmp_path):
    device = Device(tmp_path, version="20.8-0.9.7")
    device.save_network(NETWORK)
    device.finish_update("20.8")

    calls = device.launch()

    assert calls == ["/data/openpilot/launch_chffrplus.sh"]
    assert not list(device.networks.iterdir())

  def test_older_agnos(self, tmp_path, capfd):
    device = Device(tmp_path, version="20.8-0.9.7")
    device.save_network(NETWORK)
    (device.generated_networks / "lo.nmconnection").touch()
    device.finish_update("10.1.1")

    device.launch()

    network, = device.disk.iterdir()
    assert network.name == NETWORK
    assert stat.S_IMODE(network.stat().st_mode) == 0o600
    assert network.read_text() == f"psk={PASSWORD}\n"
    assert PASSWORD not in "".join(capfd.readouterr())
