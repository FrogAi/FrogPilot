import subprocess
import tempfile

from pathlib import Path

from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.common import frogpilot_paths


def create_files(tree, files):
  for file in files:
    (tree / file).parent.mkdir(exist_ok=True, parents=True)
    (tree / file).touch()


class TestFrogPilotFinishBuild(OpenpilotTestCase):
  def test_leftovers(self):
    with tempfile.TemporaryDirectory() as directory:
      tree = Path(directory)

      create_files(tree, ["common/libvendored.a", "common/params.py", "openpilot/selfdrive/modeld/models/driving.onnx"])
      (tree / ".gitignore").write_text("*.a\n*.o\n*.pyc\n*.so\n")
      subprocess.check_call(["git", "init"], cwd=tree)
      subprocess.check_call(["git", "add", "--force", "."], cwd=tree)

      create_files(tree, [".sconsign.dblite", "common/__pycache__/params.pyc", "common/libcommon.a", "common/params.os", "common/params.so",
                          "common/util.o", "openpilot/selfdrive/modeld/models/driving_tinygrad.pkl"])

      subprocess.check_call([Path(frogpilot_paths.FROGPILOT_DIR) / "tools/release/frogpilot_finish_build.sh"], cwd=tree)

      files = {str(path.relative_to(tree)) for path in tree.rglob("*") if path.is_file() and ".git" not in path.parts}

    assert files == {".gitignore", "common/libvendored.a", "common/params.py", "common/params.so",
                     "openpilot/selfdrive/modeld/models/driving_tinygrad.pkl", "prebuilt"}
