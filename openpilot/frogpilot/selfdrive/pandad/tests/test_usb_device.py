from unittest.mock import MagicMock, patch

from openpilot.common.test import OpenpilotTestCase
from panda import Panda

DOS_SERIAL = "d" * 24
RED_SERIAL = "e" * 24


def usb_device(serial, hw_type):
  device = MagicMock()
  device.getbcdDevice.return_value = ord(hw_type) << 8
  device.getProductID.return_value = Panda.USB_PIDS[1]
  device.getSerialNumber.return_value = serial
  device.getVendorID.return_value = Panda.USB_VIDS[1]

  return device


class TestUsbDevice(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.dos = usb_device(DOS_SERIAL, Panda.HW_TYPE_DOS)
    self.red = usb_device(RED_SERIAL, Panda.HW_TYPE_RED_PANDA)

  def test_red_panda_only_by_serial(self):
    with patch("panda.python.usb1.USBContext") as context:
      context.return_value.getDeviceList.return_value = [self.red, self.dos]

      for serial, connected_serial in ((None, DOS_SERIAL), (RED_SERIAL, RED_SERIAL)):
        with self.subTest(serial):
          assert Panda.usb_connect(serial)[2] == connected_serial

  def test_wait_for_internal_panda(self):
    with patch("panda.python.usb1.USBContext") as context:
      for devices, serial, found in (([self.red], None, False), ([self.red], RED_SERIAL, True), ([self.red, self.dos], None, True)):
        with self.subTest(devices=len(devices), serial=serial):
          context.return_value.__enter__.return_value.getDeviceList.return_value = devices

          assert Panda.wait_for_panda(serial, timeout=0) == found
