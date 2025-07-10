import pytest
import time

import cereal.messaging as messaging
from cereal.services import SERVICE_LIST
from openpilot.common.gpio import gpio_read
from openpilot.selfdrive.test.helpers import with_processes
from openpilot.system.manager.process_config import managed_processes
from openpilot.system.hardware.tici.pins import GPIO
from openpilot.system.ubloxd import pigeond

SAVE_ALMANAC = b"\xb5\x62\x09\x14\x04\x00\x00"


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
    self.replies = b""
    self.sent = []

  def receive(self):
    if self.replies:
      replies, self.replies = self.replies, b""
      return replies
    return b"position"

  def send(self, dat):
    self.sent.append(dat)
    if dat.startswith(SAVE_ALMANAC):
      self.replies += pigeond.UBLOX_SOS_ACK


class TestRunReceiving:
  @pytest.fixture(autouse=True)
  def setup_pigeon(self, mocker):
    self.pigeon = FakePigeon()

    mocker.patch.object(pigeond, "time", FakeClock())

  def test_almanac_saved_every_5_minutes(self, mocker):
    pigeond.run_receiving(self.pigeon, mocker.Mock(), duration=11 * 60)

    assert sum(dat.startswith(SAVE_ALMANAC) for dat in self.pigeon.sent) == 2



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
