import subprocess
from pathlib import Path


JOTPLUGGLER_DIR = Path(__file__).parent


from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.drive_helpers import CONTROL_N
from openpilot.tools.jotpluggler.generate_event_extractors import MAX_LIST_SIZE
class TestJotpluggler(OpenpilotTestCase):
  def test_help(self):
    result = subprocess.run(["./jotpluggler", "-h"], cwd=JOTPLUGGLER_DIR, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "Usage:" in result.stderr

  def test_plan_is_plotted(self):
    assert MAX_LIST_SIZE >= CONTROL_N
