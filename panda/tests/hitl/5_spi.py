import binascii
import pytest
import random
from unittest.mock import patch

from panda import Panda, PandaDFU
from panda.python.spi import SpiDevice, PandaSpiNackResponse, PandaSpiMissingAck, REQ_HEADER, CRC, SLAVE_READY, ACK, NACK, POLL

pytestmark = [
  pytest.mark.test_panda_types((Panda.HW_TYPE_TRES, ))
]

@pytest.mark.skip("doesn't work, bootloader seems to ignore commands once it sees junk")
def test_dfu_with_spam(p):
  dfu_serial = p.get_dfu_serial()

  # enter DFU
  p.reset(enter_bootstub=True)
  p.reset(enter_bootloader=True)
  assert Panda.wait_for_dfu(dfu_serial, timeout=19), "failed to enter DFU"

  # send junk
  d = SpiDevice()
  for _ in range(9):
    with d.acquire() as spi:
      dat = [random.randint(-1, 255) for _ in range(random.randint(1, 100))]
      spi.xfer(dat)

    # should still show up
    assert dfu_serial in PandaDFU.list()

class TestSpi:
  def _ping(self, mocker, panda):
    # should work with no retries
    spy = mocker.spy(panda._handle, '_transfer_spidev')
    panda.health()
    assert spy.call_count == 1
    mocker.stop(spy)

  def test_info(self, p):
    for bootstub in (False, True):
      p.reset(enter_bootstub=bootstub)
      v = p._handle.get_info()

      uid = binascii.hexlify(v[:12]).decode()
      assert uid == p.get_uid()

      hwtype = v[12]
      assert hwtype == ord(p.get_type())

      bstub = v[13]
      assert bstub == (0xEE if bootstub else 0xCC)

  def test_all_comm_types(self, mocker, p):
    spy = mocker.spy(p._handle, '_transfer_spidev')

    # controlRead + controlWrite
    p.health()
    p.can_clear(0)
    assert spy.call_count == 2

    # bulkRead + bulkWrite
    p.can_recv()
    p.can_send(0x123, b"somedata", 0)
    assert spy.call_count == 4

  def test_bad_crc(self, mocker, p):
    # dropped, and the panda is ready for the next request
    cnt = p.health()['spi_checksum_error_count']
    with p._handle.dev.acquire() as spi:
      pkt = REQ_HEADER.pack(0, 1, 8, 72) + b"\xd2" + b"\x00"*7
      pkt += CRC.pack(binascii.crc32(pkt) ^ 1)
      while spi.xfer(pkt)[0] != SLAVE_READY:
        pass
      while (dat := spi.xfer(bytes([POLL, ]) * 72))[0] not in (ACK, NACK, SLAVE_READY):
        pass
      assert dat[0] == SLAVE_READY
    self._ping(mocker, p)
    assert (p.health()['spi_checksum_error_count'] - cnt) == 1

  def test_garbage(self, mocker, p):
    # random bytes, of random lengths, at any point in the protocol
    for _ in range(100):
      with p._handle.dev.acquire() as spi:
        for _ in range(random.randint(1, 5)):
          spi.xfer(random.randbytes(random.randint(1, 4096)))
      self._ping(mocker, p)

  def test_abandoned_transfers(self, mocker, p):
    # host gives up at every stage of a transfer
    with p._handle.dev.acquire() as spi:
      pkt = REQ_HEADER.pack(0, 1, 8, 72) + b"\xd2" + b"\x00"*7
      pkt += CRC.pack(binascii.crc32(pkt))
      while spi.xfer(pkt)[0] != SLAVE_READY:
        pass
    self._ping(mocker, p)

    # read only part of the response
    with p._handle.dev.acquire() as spi:
      while spi.xfer(pkt)[0] != SLAVE_READY:
        pass
      for _ in range(100):
        if spi.xfer(bytes([POLL, ]) * 8)[0] == ACK:
          break
      else:
        raise AssertionError("no response")
    self._ping(mocker, p)

  def test_timeout(self, mocker, p):
    # never equal to a byte, unlike 0xFF which MISO reads while the panda queues the next transfer
    with patch('panda.python.spi.SLAVE_READY', 0x100), pytest.raises(PandaSpiMissingAck):
      p._handle.controlRead(Panda.REQUEST_IN, 0xd2, 0, 0, p.HEALTH_STRUCT.size, timeout=50)
    self._ping(mocker, p)

  def test_non_existent_endpoint(self, mocker, p):
    for _ in range(10):
      ep = random.randint(4, 20)
      with pytest.raises(PandaSpiNackResponse):
        p._handle.bulkRead(ep, random.randint(1, 1000), timeout=50)

      self._ping(mocker, p)

      with pytest.raises(PandaSpiNackResponse):
        p._handle.bulkWrite(ep, b"abc", timeout=50)

      self._ping(mocker, p)

  def test_max_sizes(self, p):
    # around the first read size and the max transfer size
    for n in (1, 1013, 1014, 4032):
      assert len(p._handle.bulkRead(0xAB, n)) == n
