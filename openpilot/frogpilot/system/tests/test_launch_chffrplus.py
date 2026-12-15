import subprocess
import tempfile

from pathlib import Path

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase

AGNOS_PY = "openpilot/common/hardware/comma/agnos.py"
LAUNCHER = "launch_chffrplus.sh"

# Stands for AGNOS 12.8, where Weston runs
START = """
sudo() {
  if [ "$1" == "reboot" ]; then
    exit
  fi
}

systemctl() {
  true
}

agnos_init
"""


class TestAgnosUpdateUnderWeston(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    self.old_openpilot = self.root / "data/safe_staging/old_openpilot"
    self.openpilot = self.root / "data/openpilot"

    launcher = (Path(BASEDIR) / LAUNCHER).read_text().partition("function launch {")[0]
    for path in ("/data/", "/VERSION"):
      launcher = launcher.replace(path, f"{self.root}{path}")

    self.write(self.openpilot / LAUNCHER, launcher + START)
    self.write(self.openpilot / "launch_env.sh", (Path(BASEDIR) / "launch_env.sh").read_text())
    self.write(self.root / "VERSION", "12.8\n")

  def launch(self):
    subprocess.check_output([self.openpilot / LAUNCHER], timeout=30)

    return (self.root / "calls").read_text().replace(f"{self.root}/data/", "").splitlines()

  def stand_in(self, path, body):
    self.write(path, f'#!/usr/bin/env bash\necho "$0 $*" >> {self.root}/calls\n{body}')

  def write(self, path, text):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(text)
    path.chmod(0o755)

  def test_failed_download(self):
    self.stand_in(self.openpilot / AGNOS_PY, f"""
      if [ "$1" == "--verify" ]; then
        exit 1
      fi

      echo "Installing system: 34"
      sleep 0.2
      [ -f {self.root}/online ]
    """)
    spinner = self.old_openpilot / "system/ui/spinner.py"
    self.stand_in(self.old_openpilot / "system/hardware/tici/updater", f"sleep 0.2\npgrep -f {spinner} > {self.root}/spinners\ntouch {self.root}/online")
    # It keeps drawing once there's nothing left to read
    self.write(spinner, f'#!/usr/bin/env bash\nsed "s|^|$PYTHONPATH |" >> {self.root}/shown\nuntil [ -f {self.root}/online ]; do sleep 0.01; done')

    calls = self.launch()

    manifest = "openpilot/openpilot/system/hardware/comma/agnos.json"
    swap = f"openpilot/{AGNOS_PY} --swap {manifest}"
    assert calls[1:] == [swap, f"safe_staging/old_openpilot/system/hardware/tici/updater openpilot/{AGNOS_PY} {manifest}", swap]
    assert (self.root / "shown").read_text() == f"{self.old_openpilot} Installing system: 34\n" * 2
    assert not (self.root / "spinners").read_text()

  def test_fresh_install(self):
    # Prints again once a reader that couldn't start is gone
    self.stand_in(self.openpilot / AGNOS_PY, f"""
      if [ "$1" == "--verify" ]; then
        exit 1
      fi

      if [ $(grep -c swap {self.root}/calls) == 1 ]; then
        sleep 1
        echo "Installing system: 34"
      fi
    """)

    calls = self.launch()

    assert [call.split()[1] for call in calls] == ["--verify", "--swap"]
