#!/usr/bin/env python3
import binascii
import random
import struct
import unittest
from unittest import mock

from panda import Panda, PandaDFU, pack_can_buffer, unpack_can_buffer, DLC_TO_LEN
from panda.python.spi import PandaSpiHandle, STBootloaderSPIHandle

class PandaTestDfuList(unittest.TestCase):
  def test_spi_answers(self):
    for case, chip_id, uid, expected in (
      ("good", b"\x01\x04\x83", bytes(range(12)), ["0E0C0A080706"]),
      ("garbled uid", b"\x01\x04\x83", b"\xff" * 12, []),
      ("unknown chip", b"\x01\xff\xff", bytes(12), []),
      ("wrong length", b"\x02\x04\x83", bytes(12), []),
    ):
      with self.subTest(case), mock.patch("panda.python.spi.SpiDevice"), mock.patch.object(STBootloaderSPIHandle, "_cmd", side_effect=[chip_id, uid, uid]):
        self.assertEqual(PandaDFU.spi_list(), expected)

class PandaTestPackUnpack(unittest.TestCase):
  def test_panda_lib_pack_unpack(self):
    overflow_buf = b''

    to_pack = []
    for _ in range(10000):
      address = random.randint(1, (1 << 29) - 1)
      data = bytes([random.getrandbits(8) for _ in range(DLC_TO_LEN[random.randrange(0, len(DLC_TO_LEN))])])
      to_pack.append((address, 0, data, 0))

    packed = pack_can_buffer(to_pack)
    unpacked = []
    for dat in packed:
      msgs, overflow_buf = unpack_can_buffer(overflow_buf + dat)
      unpacked.extend(msgs)

    self.assertEqual(unpacked, to_pack)

class PandaTestSpi(unittest.TestCase):
  def test_garbled_response(self):
    requests = []

    def responses():
      response = struct.pack("<B4sH2s", 0xc3, requests[0][1:5], 2, b"ok")
      yield response + bytes(4)
      yield b"\x3c"
      yield response + struct.pack("<I", binascii.crc32(response))

    with mock.patch("panda.python.spi.SpiDevice") as device:
      spi = device.return_value.acquire.return_value.__enter__.return_value
      spi.xfer.side_effect = responses()
      spi.xfer2.side_effect = lambda request: requests.append(request) or b"\x3c"

      self.assertEqual(PandaSpiHandle().controlRead(0xc0, 0xd6, 0, 0, 0x40), b"ok")

    # the panda runs an id only once
    self.assertEqual(len(requests), 2)
    self.assertEqual(requests[0], requests[1])

class PandaTestUsbList(unittest.TestCase):
  def test_vendor_ids(self):
    devices = []
    for i, vid in enumerate((0xbbaa, 0x3801)):
      device = mock.Mock()
      device.getProductID.return_value = 0xddcc
      device.getSerialNumber.return_value = str(i) * 24
      device.getVendorID.return_value = vid
      devices.append(device)

    with mock.patch("panda.python.usb1.USBContext") as context:
      context.return_value.__enter__.return_value.getDeviceList.return_value = devices
      serials = Panda.usb_list()

    self.assertEqual(serials, ["0" * 24, "1" * 24])

if __name__ == "__main__":
  unittest.main()
