import pytest
from datetime import datetime

from openpilot.common.time import MIN_DATE, min_date


@pytest.mark.parametrize("systemd_date, expected", [
  (datetime(2022, 1, 1), MIN_DATE),
  (datetime(2030, 1, 1), datetime(2030, 1, 2)),
])
def test_min_date(mocker, systemd_date, expected):
  mocker.patch("openpilot.common.time.Path").return_value.stat.return_value.st_mtime = systemd_date.timestamp()

  assert min_date() == expected
