import os

from openpilot.common.test import OpenpilotTestCase
from openpilot.common.timeout import Timeout
from openpilot.system.sensord import sensord


class TestSensord(OpenpilotTestCase):
  def test_silent_imu(self, mocker):
    irq, _ = os.pipe()

    for sensor in ("LSM6DS3_Accel", "LSM6DS3_Gyro", "LSM6DS3_Temp"):
      mocker.patch.object(sensord, sensor)

    mocker.patch.object(sensord, "config_realtime_process")
    mocker.patch.object(sensord, "get_irqs_for_action", return_value=[])
    mocker.patch.object(sensord, "gpiochip_get_ro_value_fd", return_value=irq)
    mocker.patch.object(sensord, "polling_loop", lambda sensor, service, event: event.wait())

    with Timeout(10, "sensord kept running"), self.assertRaises(RuntimeError):
      sensord.main()
