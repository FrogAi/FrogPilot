from openpilot.system.hardware import hardwared

OPEN = "openpilot.system.hardware.hardwared.open"


class TestThermalZone:
  def setup_method(self):
    hardwared.last_tz.clear()

  def test_read(self, mocker):
    mocker.patch(OPEN, mocker.mock_open(read_data="42500\n"), create=True)
    assert hardwared.read_tz(0) == 42500

  def test_missing_zone(self, mocker):
    mocker.patch(OPEN, side_effect=FileNotFoundError, create=True)
    assert hardwared.read_tz(0) == 0

  def test_transient_failure_keeps_last_reading(self, mocker):
    mocker.patch(OPEN, mocker.mock_open(read_data="42500"), create=True)
    assert hardwared.read_tz(0) == 42500

    # e.g. SPMI transaction failure surfaces as EIO
    mocker.patch(OPEN, side_effect=OSError(5, "Input/output error"))
    assert hardwared.read_tz(0) == 42500

    mocker.patch(OPEN, mocker.mock_open(read_data=""))
    assert hardwared.read_tz(0) == 42500

    mocker.patch(OPEN, mocker.mock_open(read_data="43000"))
    assert hardwared.read_tz(0) == 43000

  def test_failure_without_prior_reading(self, mocker):
    mocker.patch(OPEN, mocker.mock_open(read_data="42500"), create=True)
    assert hardwared.read_tz(1) == 42500

    mocker.patch(OPEN, side_effect=OSError(5, "Input/output error"))
    assert hardwared.read_tz(0) == 0
