import bz2
import os

from openpilot.common.file_helpers import get_upload_stream


def test_get_upload_stream(tmp_path):
  # more than one of the chunks it's read in
  data = os.urandom(1024 * 1024)
  path = tmp_path / "rlog"
  path.write_bytes(data)

  stream, size = get_upload_stream(str(path), True)
  content = stream.read()

  assert len(content) == size
  assert bz2.decompress(content) == data
