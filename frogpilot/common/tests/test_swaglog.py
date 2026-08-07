from openpilot.common.swaglog import SwaglogRotatingFileHandler


class TestSwaglogRotatingFileHandler:
  def test_deletes_oldest(self, tmp_path):
    for i in range(5):
      (tmp_path / f"swaglog.{i:010}").touch()

    SwaglogRotatingFileHandler(str(tmp_path / "swaglog"), backup_count=3).close()

    assert sorted(path.name for path in tmp_path.iterdir()) == ["swaglog.0000000003", "swaglog.0000000004", "swaglog.0000000005"]
