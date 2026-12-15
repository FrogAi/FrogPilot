import requests

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.navigation import navd


def refuse(url, **kwargs):
  response = requests.Response()
  response._content = url.encode()
  response.status_code = 422
  response.url = url

  return response


class TestNavd(OpenpilotTestCase):
  def test_uploads_paused(self, mocker):
    params = Params()

    mocker.patch.object(navd, "Api")
    mocker.patch.object(navd.requests, "get", refuse)

    engine = navd.RouteEngine(None, mocker.MagicMock(), params=params)
    engine.last_position = (1.25, 2.5)

    for no_uploads, only_while_driving, lines in ((False, False, 3), (True, False, 0), (True, True, 3)):
      params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)

      with self.assertLogs(cloudlog) as logs:
        engine.calculate_route((3.75, 4.5))

      assert sum("1.25" in line for line in logs.output) == lines, (no_uploads, only_while_driving)
