import json
import lzma
import os
import requests
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from unittest.mock import mock_open, patch

TEST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(TEST_DIR, "../agnos.json")


from openpilot.common.hardware.comma import agnos
from openpilot.common.hardware.comma.agnos import StreamingDecompressor
from openpilot.common.test import OpenpilotTestCase
class TestAgnosUpdater(OpenpilotTestCase):

  def test_manifest(self):
    with open(MANIFEST) as f:
      m = json.load(f)

    for img in m:
      r = requests.head(img['url'], timeout=10)
      r.raise_for_status()
      assert r.headers['Content-Type'] == "application/x-xz"
      if not img['sparse']:
        assert img['hash'] == img['hash_raw']

  # FrogPilot variables
  def load_manifest(self, manifest, model, soc_id):
    files = {"/sys/devices/soc0/soc_id": f"{soc_id}\n", "/sys/firmware/devicetree/base/model": f"comma {model}\0"}

    with patch.object(agnos, "open", side_effect=lambda path: mock_open(read_data=files[path])(), create=True):
      return agnos.load_manifest(manifest)

  def load_partitions(self, partitions, model, soc_id):
    with tempfile.TemporaryDirectory() as d:
      manifest = os.path.join(d, "agnos.json")
      with open(manifest, "w") as f:
        json.dump(partitions, f)

      return self.load_manifest(manifest, model, soc_id)

  def test_bootloader_for_device(self):
    newer_tizi_hash = agnos.NEWER_TIZI_REFUSED_ABL_HASH
    unseen_hash = "0" * 64

    for model, soc_id, supported, refused in (
      ("mici", "348", (newer_tizi_hash, unseen_hash), agnos.TICI_ABL_HASHES),
      ("tici", "321", agnos.TICI_ABL_HASHES, (newer_tizi_hash, unseen_hash)),
      ("tizi", "321", (*agnos.TICI_ABL_HASHES, newer_tizi_hash, unseen_hash), ()),
      ("tizi", "348", (unseen_hash,), (*agnos.TICI_ABL_HASHES, newer_tizi_hash, newer_tizi_hash.upper())),
    ):
      for abl_hash in supported:
        partitions = [{"hash_raw": abl_hash, "name": "abl"}]

        assert self.load_partitions(partitions, model, soc_id) == partitions, (model, soc_id, abl_hash)

      for abl_hash in refused:
        with self.assertRaises(agnos.FrogPilotUnsupportedManifestError, msg=(model, soc_id, abl_hash)):
          self.load_partitions([{"hash_raw": abl_hash, "name": "abl"}], model, soc_id)

  def test_manifest_for_device(self):
    for model, soc_id, manifest in (
      ("mici", "348", "agnos.json"),
      ("tici", "321", "c3_agnos.json"),
      ("tizi", "321", "agnos.json"),
      ("tizi", "348", "agnos.json"),
    ):
      with open(os.path.join(TEST_DIR, "..", manifest)) as f:
        assert self.load_manifest(MANIFEST, model, soc_id) == json.load(f), (model, soc_id)

  def test_no_bootloader(self):
    with self.assertRaises(agnos.FrogPilotUnsupportedManifestError):
      self.load_partitions([{"hash_raw": "0" * 64, "name": "xbl"}], "tizi", "321")

  def test_refused_before_writing(self):
    for function in (agnos.flash_agnos_update, agnos.swap):
      with patch.object(agnos, "load_manifest", side_effect=agnos.FrogPilotUnsupportedManifestError), patch.object(agnos, "subprocess") as commands:
        with self.assertRaises(agnos.FrogPilotUnsupportedManifestError, msg=function.__name__):
          function(MANIFEST, 1, mock.MagicMock())

      assert not commands.mock_calls, function.__name__


class TestAgnosResume(OpenpilotTestCase):
  def download(self, drops, resumes=True):
    raw = os.urandom(3 * 1024 * 1024)
    blob = lzma.compress(raw)
    ranges = []

    class Handler(BaseHTTPRequestHandler):
      def log_message(self, format: str, *args: object) -> None:  # noqa: A002  # stdlib override
        pass

      def do_GET(self):
        start = int(self.headers.get('Range', 'bytes=0-')[6:].rstrip('-'))
        ranges.append(start)
        if not resumes:
          start = 0
        self.send_response(206 if start else 200)
        self.send_header('Content-Length', str(len(blob) - start))
        self.end_headers()
        self.wfile.write(blob[start:len(blob) if len(ranges) > drops else start + len(blob) // 3])

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
      with mock.patch('openpilot.common.hardware.comma.agnos.time.sleep'):
        d = StreamingDecompressor(f"http://127.0.0.1:{server.server_address[1]}/img.xz")
        return b''.join(iter(lambda: d.read(1024 * 1024), b'')) == raw, ranges
    finally:
      server.shutdown()
      server.server_close()

  def test_resume_after_dropped_connection(self):
    good, ranges = self.download(drops=2)
    assert good
    assert len(ranges) == 3 and 0 == ranges[0] < ranges[1] < ranges[2], ranges

  def test_server_that_cannot_resume(self):
    # flash_agnos_update only retries requests' own errors
    with self.assertRaises(requests.exceptions.RequestException):
      self.download(drops=1, resumes=False)

  def test_no_network_gives_up_at_once(self):
    with mock.patch('openpilot.common.hardware.comma.agnos.requests.get', side_effect=requests.exceptions.ConnectionError) as get:
      with self.assertRaises(requests.exceptions.ConnectionError):
        StreamingDecompressor("http://127.0.0.1/img.xz").read(1)
    assert get.call_count == 1
