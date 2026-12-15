import json
import lzma
import os
import requests
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

TEST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(TEST_DIR, "../agnos.json")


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
