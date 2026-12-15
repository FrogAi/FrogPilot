import os

from unittest.mock import patch

from openpilot.common.hardware import HARDWARE
from openpilot.common.test import OpenpilotTestCase
from panda.python import spi


class TestSpiDevice(OpenpilotTestCase):
  def test_comma_3_stays_on_usb(self):
    with patch.object(HARDWARE, "get_device_type", return_value="tici"), patch.object(spi, "DEV_PATH", os.devnull):
      with self.assertRaises(spi.PandaSpiUnavailable):
        spi.SpiDevice()
