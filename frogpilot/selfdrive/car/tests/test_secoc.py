from openpilot.selfdrive.car.secoc import add_mac

KEY = bytes(range(16))  # made up, and the expected code for it is from OpenSSL's CMAC


class TestSecOC:
  def test_add_mac(self):
    payload = bytes.fromhex("8100006400000000")
    assert add_mac(KEY, 0x1234, 0xABCDE, 0x1F7, [0x2E4, 0, payload, 0]) == [0x2E4, 0, bytes.fromhex("81000064e39e6c86"), 0]
