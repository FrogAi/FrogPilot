import io
import json
import os
import requests
import zstandard as zstd

from requests.adapters import HTTPAdapter

from openpilot.cereal import log
from openpilot.common.hardware.hw import Paths
from openpilot.common.test import Mocker, OpenpilotTestCase
from openpilot.system.loggerd.xattr_cache import setxattr

from openpilot.frogpilot.system.loggerd import frogpilot_log_filter, frogpilot_uploader

STORAGE_LINK = "https://storage.invalid/log"


def make_segment(segment, car, is_shared=True):
  path = os.path.join(Paths.log_root(), segment)
  os.makedirs(path)

  with open(os.path.join(path, "rlog.zst"), "wb") as f:
    f.write(zstd.compress(log.Event.new_message(carParams={"carFingerprint": car}).to_bytes()))

  if is_shared:
    setxattr(path, frogpilot_uploader.SHARE_ATTR_NAME, b"1")


class TestFrogPilotUploader(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.answers = []
    self.asked = []
    self.sent = []

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(frogpilot_uploader, "get_key_pair", return_value=("ES256", "private", "public"))
    mocker.patch.object(HTTPAdapter, "send", autospec=True, side_effect=self.answer)
    self.sleep = mocker.patch.object(frogpilot_uploader, "time").sleep
    self.sm = mocker.MagicMock()

    self.process = frogpilot_uploader.FrogPilotUploader()
    self.process.params.put("FrogPilotApiToken", "token", block=True)
    self.process.sm = self.sm
    self.set_network(networkType="wifi")

  def answer(self, adapter, request, **kwargs):
    response = requests.Response()

    if request.url == STORAGE_LINK:
      self.sent.append(request)

      response.status_code = 200
    else:
      self.asked += json.loads(request.body)["files"]

      response.status_code, link = self.answers.pop(0)
      response.raw = io.BytesIO(json.dumps({"links": [link]}).encode())

      if response.status_code == 429:
        response.headers["Retry-After"] = "90"

    return response

  def set_network(self, **device_state):
    self.sm.__getitem__.return_value = log.DeviceState.new_message(**device_state)

  def test_failed_answer(self):
    segments = ["00000001--0123456789--0", "00000001--0123456789--1"]

    for segment in segments:
      make_segment(segment, "TOYOTA_COROLLA")

    waits = []

    self.answers = [(500, None), (429, None), (200, None), (200, STORAGE_LINK)]
    self.sleep.side_effect = lambda delay: waits.append((delay, frogpilot_uploader.get_shared_segments()))

    self.process.run()

    assert waits == [(60, segments), (90, segments)]
    assert [file["segment"] for file in self.asked] == [0, 0, 0, 1]
    assert len(self.sent) == 1
    assert frogpilot_uploader.get_shared_segments() == []

  def test_network_drops(self):
    make_segment("00000001--0123456789--0", "TOYOTA_COROLLA")

    networks = [{"networkType": "wifi"}, {"networkType": "wifi"}, {"networkType": "cell4G"}, {"networkMetered": True, "networkType": "wifi"},
                {"networkType": "wifi"}]
    waits = []

    self.answers = [(200, STORAGE_LINK)]
    self.sleep.side_effect = lambda delay: waits.append((len(self.asked), len(self.sent)))
    self.sm.update.side_effect = lambda timeout: self.set_network(**networks.pop(0))

    self.process.run()

    assert waits == [(1, 0), (1, 0)]
    assert len(self.sent) == 1

  def test_order(self):
    make_segment("00000002--0123456789--0", "HONDA_CIVIC")
    make_segment("00000001--0123456789--10", "TOYOTA_COROLLA")
    make_segment("00000001--0123456789--9", "TOYOTA_COROLLA", is_shared=False)
    make_segment("00000001--0123456789--8", "TOYOTA_COROLLA")

    self.answers = [(200, STORAGE_LINK)] * 3

    self.process.run()

    details = f'{{"filter_version":{frogpilot_log_filter.FILTER_VERSION}}}'
    assert [(file["car"], file["details"], file["kind"], file["segment"]) for file in self.asked] == [
      ("TOYOTA_COROLLA", details, "log", 8),
      ("TOYOTA_COROLLA", details, "log", 10),
      ("HONDA_CIVIC", details, "log", 0),
    ]

    drives = [file["drive"] for file in self.asked]
    assert drives[0] == drives[1] != drives[2]

    for drive in drives:
      self.assertRegex(drive, "^[0-9a-f]{32}$")

    for file, request in zip(self.asked, self.sent, strict=True):
      assert file["size"] == int(request.headers["Content-Length"]) == len(request.body.read())
      assert request.headers["x-amz-meta-capture"] == file["details"]
      assert "Authorization" not in request.headers

    assert frogpilot_uploader.get_shared_segments() == []
