from collections import namedtuple
from pathlib import Path
from collections.abc import Sequence
from unittest import mock

import openpilot.system.loggerd.deleter as deleter
from openpilot.system.loggerd.xattr_cache import _setxattr
from openpilot.system.loggerd.tests.loggerd_tests_common import UploaderTestCase

Stats = namedtuple("Stats", ['f_bavail', 'f_blocks', 'f_frsize'])


class TestDeleter(UploaderTestCase):
  # Deletion behavior is independent of file size; use smaller files to keep these tests fast.
  def make_file_with_data(self, f_dir: str, fn: str, size_mb: float = .001, lock: bool = False,
                          upload_xattr: bytes | None = None, preserve_xattr: bytes | None = None) -> Path:
    return super().make_file_with_data(f_dir, fn, size_mb, lock, upload_xattr, preserve_xattr)

  def fake_statvfs(self, d):
    return self.fake_stats

  def setup_method(self):
    self.f_type = "fcamera.hevc"
    super().openpilot_setup_method()
    self.fake_stats = Stats(f_bavail=0, f_blocks=10, f_frsize=4096)
    self.enterContext(mock.patch.object(deleter.os, "statvfs", self.fake_statvfs))

  def test_delete(self):
    f_path = self.make_file_with_data(self.seg_dir, self.f_type)
    assert deleter.deleter_step() == (True, str(f_path.parent))
    assert not f_path.exists()

  def assertDeleteOrder(self, f_paths: Sequence[Path]) -> None:
    deleted_order = []
    for _ in f_paths:
      out_of_space, deleted_path = deleter.deleter_step()
      assert out_of_space and deleted_path is not None
      deleted_order.append(next(f for f in f_paths if f.parent == Path(deleted_path)))

    assert deleted_order == f_paths, "Files not deleted in expected order"

  def test_delete_order(self):
    self.assertDeleteOrder([
      self.make_file_with_data(self.seg_format.format(0), self.f_type),
      self.make_file_with_data(self.seg_format.format(1), self.f_type),
      self.make_file_with_data(self.seg_format2.format(0), self.f_type),
    ])

  def test_delete_many_preserved(self):
    self.assertDeleteOrder([
      self.make_file_with_data(self.seg_format.format(0), self.f_type),
      self.make_file_with_data(self.seg_format.format(1), self.f_type, preserve_xattr=deleter.PRESERVE_ATTR_VALUE),
      self.make_file_with_data(self.seg_format.format(2), self.f_type),
    ] + [
      self.make_file_with_data(self.seg_format2.format(i), self.f_type, preserve_xattr=deleter.PRESERVE_ATTR_VALUE)
      for i in range(5)
    ])

  def test_delete_preserved_after_first_step(self):
    old = self.make_file_with_data(self.seg_format.format(0), self.f_type)
    bookmarked = self.make_file_with_data(self.seg_format.format(1), self.f_type)
    newer = self.make_file_with_data(self.seg_format2.format(0), self.f_type)
    assert deleter.deleter_step() == (True, str(old.parent))

    # loggerd sets the preserve attribute from its own process, bypassing this process's xattr cache
    _setxattr(str(bookmarked.parent), deleter.PRESERVE_ATTR_NAME, deleter.PRESERVE_ATTR_VALUE)
    self.assertDeleteOrder([newer, bookmarked])

  def test_delete_last(self):
    self.assertDeleteOrder([
      self.make_file_with_data(self.seg_format.format(1), self.f_type),
      self.make_file_with_data(self.seg_format2.format(0), self.f_type),
      self.make_file_with_data("clips", "clip.mp4"),
      self.make_file_with_data(self.seg_format.format(0), self.f_type, preserve_xattr=deleter.PRESERVE_ATTR_VALUE),
      self.make_file_with_data("boot", self.seg_format[:-4]),
      self.make_file_with_data("crash", self.seg_format2[:-4]),
    ])

  def test_delete_clips_after_routes(self):
    # route names sort after "clips" from route 3328 (0xd00) on
    self.assertDeleteOrder([
      self.make_file_with_data("00000cff--4c4e99b08b--0", self.f_type),
      self.make_file_with_data("00000d00--0ac3964c96--0", self.f_type),
      self.make_file_with_data("clips", "clip.mp4"),
    ])

  def test_delete_dir_named_preserved(self):
    # sorted by name like any other directory, not as a preserved segment
    self.assertDeleteOrder([
      self.make_file_with_data("preserved", self.f_type),
      self.make_file_with_data("recordings", self.f_type),
    ])

  def test_no_delete_when_available_space(self):
    f_path = self.make_file_with_data(self.seg_dir, self.f_type)

    block_size = 4096
    available = (10 * 1024 * 1024 * 1024) / block_size  # 10GB free
    self.fake_stats = Stats(f_bavail=available, f_blocks=10, f_frsize=block_size)

    assert deleter.deleter_step() == (False, None)
    assert f_path.exists(), "File deleted with available space"

  def test_no_delete_with_lock_file(self):
    f_path = self.make_file_with_data(self.seg_dir, self.f_type, lock=True)

    assert deleter.deleter_step() == (True, None)
    assert f_path.exists(), "File deleted when locked"

  def test_unreadable_directories_are_left_alone(self, monkeypatch):
    unreadable = self.make_file_with_data(self.seg_format.format(0), self.f_type, preserve_xattr=deleter.PRESERVE_ATTR_VALUE)
    unlistable = self.make_file_with_data(self.seg_format.format(1), self.f_type)
    vanished = self.make_file_with_data(self.seg_format.format(2), self.f_type)
    deletable = self.make_file_with_data(self.seg_format.format(3), self.f_type)
    getxattr, listdir = deleter.getxattr_uncached, deleter.os.listdir

    def fail(original, bad, error):
      def call(path, *args):
        if path == str(bad.parent):
          raise error
        return original(path, *args)
      return call

    monkeypatch.setattr(deleter, "getxattr_uncached", fail(fail(getxattr, vanished, FileNotFoundError()), unreadable, OSError(5, "Input/output error")))
    monkeypatch.setattr(deleter.os, "listdir", fail(listdir, unlistable, PermissionError()))
    assert deleter.deleter_step() == (True, str(deletable.parent))
    assert deleter.deleter_step() == (True, None)
    assert unreadable.exists() and unlistable.exists()
