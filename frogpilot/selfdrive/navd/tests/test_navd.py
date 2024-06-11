import json
import requests

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.navd import navd
from openpilot.selfdrive.navd.helpers import Coordinate


def refuse(url, **kwargs):
  response = requests.Response()
  response._content = url.encode()
  response.status_code = 422
  response.url = url

  return response


class TestNavd:
  def test_uploads_paused(self, caplog, mocker):
    params = Params()
    params.put("NavDestination", json.dumps({"latitude": 3.75, "longitude": 4.5}))

    mocker.patch.object(cloudlog, "handlers", [caplog.handler])
    mocker.patch.object(navd, "Api")
    mocker.patch.object(navd.requests, "get", refuse)

    for no_uploads, only_while_driving, lines in ((False, False, 4), (True, False, 0), (True, True, 4)):
      params.put_bool("DisableOnroadUploads", only_while_driving)
      params.put_bool("NoUploads", no_uploads)

      engine = navd.RouteEngine(None, mocker.MagicMock())
      engine.last_position = Coordinate(1.25, 2.5)

      caplog.clear()
      engine.recompute_route()

      assert sum("3.75" in caplog.handler.format(record) for record in caplog.records) == lines, (no_uploads, only_while_driving)
