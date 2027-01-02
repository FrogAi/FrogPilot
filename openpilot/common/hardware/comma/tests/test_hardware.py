from openpilot.common.hardware.comma import hardware
from openpilot.common.test import OpenpilotTestCase


class TestHardware(OpenpilotTestCase):
  def test_wifi_metered(self, mocker):
    connect = mocker.patch.object(hardware, "open_dbus_connection")
    ask = connect.return_value.__enter__.return_value.send_and_get_reply

    for case, answer, metered in (("metered", 1, True), ("guessed metered", 3, True), ("guessed unmetered", 4, False)):
      ask.return_value.body = (("u", answer),)

      assert hardware.HardwareComma().get_network_metered(hardware.NetworkType.wifi) == metered, case
      assert ask.call_args.args[0].body == ("org.freedesktop.NetworkManager", "Metered"), case

    ask.side_effect = TimeoutError

    assert not hardware.HardwareComma().get_network_metered(hardware.NetworkType.wifi)
