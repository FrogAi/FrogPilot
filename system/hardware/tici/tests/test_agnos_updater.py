import itertools
import json
import lzma
import os
import pytest
import requests
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from openpilot.system.hardware.tici.agnos import StreamingDecompressor

TEST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(TEST_DIR, "../agnos.json")


class TestAgnosUpdater:

  def test_manifest(self):
    with open(MANIFEST) as f:
      m = json.load(f)

    for img in m:
      r = requests.head(img['url'], allow_redirects=True, timeout=10)
      r.raise_for_status()
      assert r.headers['Content-Type'] in ("application/octet-stream", "application/x-xz")
      if not img['sparse']:
        assert img['hash'] == img['hash_raw']


class TestAgnosResume:
  def download(self, mocker, drops, resumes=True):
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
      mocker.patch('openpilot.system.hardware.tici.agnos.time.sleep')
      d = StreamingDecompressor(f"http://127.0.0.1:{server.server_address[1]}/img.xz")
      return b''.join(iter(lambda: d.read(1024 * 1024), b'')) == raw, ranges
    finally:
      server.shutdown()
      server.server_close()

  def test_resume_after_dropped_connection(self, mocker):
    good, ranges = self.download(mocker, drops=2)
    assert good
    assert len(ranges) == 3 and 0 == ranges[0] < ranges[1] < ranges[2], ranges

  def test_server_that_cannot_resume(self, mocker):
    # flash_agnos_update only retries requests' own errors
    with pytest.raises(requests.exceptions.RequestException):
      self.download(mocker, drops=1, resumes=False)

  def test_no_network_gives_up_at_once(self, mocker):
    get = mocker.patch('openpilot.system.hardware.tici.agnos.requests.get', side_effect=requests.exceptions.ConnectionError)
    with pytest.raises(requests.exceptions.ConnectionError):
      StreamingDecompressor("http://127.0.0.1/img.xz").read(1)
    assert get.call_count == 1

  def test_lost_network_gives_up(self, mocker):
    def drop():
      yield lzma.compress(os.urandom(1024))[:512]
      raise requests.exceptions.ChunkedEncodingError

    # every try takes a minute
    mocker.patch('openpilot.system.hardware.tici.agnos.time').monotonic.side_effect = itertools.count(step=60)
    first = mocker.Mock(iter_content=lambda chunk_size: drop(), status_code=200)
    get = mocker.patch('openpilot.system.hardware.tici.agnos.requests.get', side_effect=[first] + [requests.exceptions.ConnectionError] * 9)
    with pytest.raises(requests.exceptions.ConnectionError):
      StreamingDecompressor("http://127.0.0.1/img.xz").read(1024)
    assert get.call_count == 6
