import json
import logging
import pytest

from pathlib import Path

from openpilot.common.basedir import BASEDIR
from openpilot.system.hardware.tici import agnos

# AGNOS 13.1's, the first of comma's that refuses to start a comma 3
NEWER_BOOTLOADER = [{"hash_raw": "556bbb4ed1c671402b217bd2f3c07edce4f88b0bbd64e92241b82e396aa9ebee", "name": "abl"}]


@pytest.fixture
def comma_3(mocker):
  mock_model(mocker, "tici")


def mock_model(mocker, model):
  mocker.patch.object(agnos, "open", mocker.mock_open(read_data=f"comma {model}\0"), create=True)


class TestManifest:
  @pytest.mark.parametrize("update", [NEWER_BOOTLOADER, []])
  @pytest.mark.parametrize(("function", "arguments"), [
    (agnos.flash_agnos_update, (0, logging)),
    (agnos.swap, (0, logging)),
    (agnos.verify_agnos_update, (0,))
  ])
  def test_comma_3_refuses_other_bootloaders(self, comma_3, mocker, tmp_path, function, arguments, update):
    manifest = tmp_path / "agnos.json"
    manifest.write_text(json.dumps(update))

    mocker.patch.object(agnos.os, "system", side_effect=RuntimeError)
    mocker.patch.object(agnos.subprocess, "check_output", side_effect=RuntimeError)

    with pytest.raises(agnos.FrogPilotUnsupportedManifestError):
      function(manifest, *arguments)

  def test_comma_3_takes_own_manifest(self, comma_3):
    assert agnos.load_manifest(Path(BASEDIR) / agnos.AGNOS_MANIFEST_FILE)

  @pytest.mark.parametrize(("model", "manifest"), [("tici", "c3_agnos.json"), ("tizi", "agnos.json")])
  def test_manifest_for_device(self, mocker, tmp_path, model, manifest):
    (tmp_path / "agnos.json").write_text(json.dumps(NEWER_BOOTLOADER))
    (tmp_path / "c3_agnos.json").write_text(json.dumps([{"hash_raw": agnos.TICI_ABL_HASHES[0], "name": "abl"}]))
    (tmp_path / "link.json").symlink_to("agnos.json")

    mock_model(mocker, model)

    assert agnos.load_manifest(tmp_path / "link.json") == json.loads((tmp_path / manifest).read_text())
