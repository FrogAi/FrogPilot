import json
import pytest
import struct
import time
from datetime import datetime, UTC

import cereal.messaging as messaging
from cereal.services import SERVICE_LIST
from openpilot.common.gpio import gpio_read
from openpilot.common.params import Params
from openpilot.selfdrive.test.helpers import with_processes
from openpilot.system.manager.process_config import managed_processes
from openpilot.system.hardware.tici.pins import GPIO
from openpilot.system.ubloxd import pigeond

SAVE_ALMANAC = b"\xb5\x62\x09\x14\x04\x00\x00"
SEND_POSITION = b"\xb5\x62\x13\x40\x14\x00"
SEND_TIME = b"\xb5\x62\x13\x40\x18\x00"


class FakeClock:
  def __init__(self):
    self.now = 0.

  def monotonic(self):
    self.now += 0.1
    return self.now

  def sleep(self, seconds):
    self.now += seconds


class FakePigeon(pigeond.TTYPigeon):
  def __init__(self):
    self.received = []
    self.replies = b""
    self.sent = []

  def receive(self):
    if self.replies:
      replies, self.replies = self.replies, b""
      return replies
    return self.received.pop(0) if self.received else b"position"

  def send(self, dat):
    self.sent.append(dat)
    if dat.startswith(SAVE_ALMANAC):
      self.replies += pigeond.UBLOX_SOS_ACK
    elif dat.startswith(b"\xb5\x62\x09\x14"):
      self.replies += pigeond.UBLOX_BACKUP_RESTORE_MSG + b"\x00\x00\x00\x02"
    elif dat.startswith(b"\xb5\x62\x13\x40"):
      self.replies += pigeond.UBLOX_ASSIST_ACK
    elif dat.startswith(b"\xb5\x62"):
      self.replies += pigeond.UBLOX_ACK

  def set_baud(self, baud):
    pass


class TestRunReceiving:
  @pytest.fixture(autouse=True)
  def setup_pigeon(self, mocker):
    self.pigeon = FakePigeon()

    mocker.patch.object(pigeond, "TTYPigeon", return_value=self.pigeon)
    mocker.patch.object(pigeond, "system_time_valid", return_value=True)
    mocker.patch.object(pigeond, "time", FakeClock())
    mocker.patch.object(pigeond.messaging, "PubMaster")
    mocker.patch.object(pigeond.signal, "signal")
    self.set_power = mocker.patch.object(pigeond, "set_power")

  def test_almanac_saved_every_5_minutes(self):
    pigeond.run_receiving(duration=11 * 60)

    assert sum(dat.startswith(SAVE_ALMANAC) for dat in self.pigeon.sent) == 2

  @pytest.mark.parametrize("age, expected", [
    (6 * 24 * 3600, [(1, 0, 12_345_678, -23_456_789, 3456, 10_000_000)]),
    (8 * 24 * 3600, []),
  ])
  def test_last_position_sent(self, age, expected):
    position = {"latitude": 1.2345678, "longitude": -2.3456789, "altitude": 34.56, "unixTimestampMillis": (time.time() - age) * 1000}
    Params().put("LastGPSPosition", json.dumps(position))

    pigeond.run_receiving(duration=1)

    assert [struct.unpack("<BB2xiiiI", dat[6:-2]) for dat in self.pigeon.sent if dat.startswith(SEND_POSITION)] == expected

  def test_position_not_acknowledged(self, mocker):
    mocker.patch.object(pigeond, "send_position", side_effect=TimeoutError)

    pigeond.run_receiving(duration=1)

    assert pigeond.messaging.PubMaster.return_value.send.called

  def test_power_cycle_after_invalid_data(self, mocker):
    self.pigeon.received = [b"position"] * 100 + [b"\x00"]

    pigeond.run_receiving(duration=60)

    assert self.set_power.mock_calls == [mocker.call(False), mocker.call(True)] * 2

  def test_time_sent(self, mocker):
    mocker.patch.object(pigeond, "datetime").now.return_value = datetime(2026, 1, 2, 3, 4, 5, 678901, tzinfo=UTC)

    pigeond.run_receiving(duration=1)

    msg, = (dat for dat in self.pigeon.sent if dat.startswith(SEND_TIME))
    assert struct.unpack("<HBBBBBxI", msg[10:22]) == (2026, 1, 2, 3, 4, 5, 678901000)


# TODO: test TTFF when we have good A-GNSS
@pytest.mark.tici
class TestPigeond:

  def teardown_method(self):
    managed_processes['pigeond'].stop()

  @with_processes(['pigeond'])
  def test_frequency(self):
    sm = messaging.SubMaster(['ubloxRaw'])

    # setup time
    for _ in range(int(5 * SERVICE_LIST['ubloxRaw'].frequency)):
      sm.update()

    for _ in range(int(10 * SERVICE_LIST['ubloxRaw'].frequency)):
      sm.update()
      assert sm.all_checks()

  def test_startup_time(self):
    for _ in range(5):
      sm = messaging.SubMaster(['ubloxRaw'])
      managed_processes['pigeond'].start()

      start_time = time.monotonic()
      for __ in range(10):
        sm.update(1 * 1000)
        if sm.updated['ubloxRaw']:
          break
      assert sm.recv_frame['ubloxRaw'] > 0, "pigeond didn't start outputting messages in time"

      et = time.monotonic() - start_time
      assert et < 5, f"pigeond took {et:.1f}s to start"
      managed_processes['pigeond'].stop()

  def test_turns_off_ublox(self):
    for s in (0.1, 0.5, 1, 5):
      managed_processes['pigeond'].start()
      time.sleep(s)
      managed_processes['pigeond'].stop()

      assert gpio_read(GPIO.UBLOX_RST_N) == 0
      assert gpio_read(GPIO.GNSS_PWR_EN) == 0
