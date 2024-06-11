import io
import json
import pytest
import requests
import threading

import cereal.messaging as messaging

from cereal import car, log
from openpilot.common.params import Params

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_variables
from openpilot.frogpilot.system import frogpilot_check_in, frogpilotd

ASK_FOR_STATS: dict = {"move": {}}
NEW_STATS = {"move": {"id": "move", "stats": {"FrogPilotDrives": 9}}}

COLOSSEUM = (41.8902, 12.4922)
OLD_FAITHFUL = (44.4605, -110.8281)
SOUTHERNMOST_POINT_BUOY = (24.5465, -81.7975)
SPACE_NEEDLE = (47.6205, -122.3493)
VATICAN_CITY = (41.9029, 12.4534)
VOSTOK_STATION = (-78.4645, 106.8339)


class TestFrogPilotCheckIn:
  @pytest.fixture(autouse=True)
  def setup(self, mocker):
    self.answers = []
    self.sent = []

    self.mocker = mocker
    self.before_last_answer = mocker.Mock()
    self.exception = mocker.patch.object(frogpilot_check_in.cloudlog, "exception")

    self.params = Params()

    self.pm = messaging.PubMaster(["deviceState", "gpsLocation", "gpsLocationExternal"])

    self.restart()

  def answer(self, method, endpoint, body):
    self.sent.append(json.loads(body))

    answer = self.answers.pop(0)

    if not self.answers:
      self.before_last_answer()

    if isinstance(answer, type):
      raise answer

    response = requests.Response()

    if isinstance(answer, int):
      response.status_code = answer
    else:
      response.raw = io.BytesIO(json.dumps(answer).encode())
      response.status_code = 200

    return response

  def check_in(self, *answers):
    self.process.check_in.due = True

    return self.park(*answers)

  def drive(self, *locations, gps_service="gpsLocation"):
    self.step(started=True)

    for (latitude, longitude), has_fix in locations:
      msg = messaging.new_message(gps_service)
      gps_location = getattr(msg, gps_service)
      gps_location.hasFix = has_fix
      gps_location.latitude = latitude
      gps_location.longitude = longitude
      self.pm.send(gps_service, msg)

      self.step(started=True)

    self.end_drive()

  def end_drive(self):
    assert self.process.drive is not None

    self.step(network="none")

  def get_sent(self):
    if self.process.check_in.thread.ident is not None:
      self.process.check_in.thread.join()

    sent = self.sent
    self.sent = []

    return sent

  def get_stats(self):
    return json.loads(self.params.get("FrogPilotStats"))

  def park(self, *answers):
    self.answers = list(answers)
    self.step()

    return self.get_sent()

  def restart(self):
    self.process = frogpilotd.FrogPilotD()

    self.request = self.mocker.patch.object(self.process.frogpilot_api, "request", side_effect=self.answer)

  def set_stats(self, **stats):
    self.params.put("FrogPilotStats", json.dumps(stats))

  def step(self, network="wifi", started=False):
    device_state = messaging.new_message("deviceState")
    device_state.deviceState.networkType = network
    device_state.deviceState.started = started
    self.pm.send("deviceState", device_state)

    self.process.step()

  @pytest.mark.parametrize("gps_service", ["gpsLocation", "gpsLocationExternal"])
  def test_after_drive(self, gps_service):
    for sharing, drives in (
      (True, [[(COLOSSEUM, True), (SPACE_NEEDLE, True), (COLOSSEUM, False)], [(COLOSSEUM, False)]]),
      (False, [[(COLOSSEUM, True)]]),
    ):
      self.params.put_bool("ShareFrogPilotData", sharing)

      for locations in drives:
        self.drive(*locations, gps_service=gps_service)

      assert len(self.park(204)) == 1, sharing
      assert json.loads(self.params.get("NearestCity")) == {"city": "Seattle", "country": "United States", "state": "Washington"}, sharing

  def test_at_start(self):
    self.mocker.patch.object(frogpilotd, "system_time_valid", return_value=True)
    self.mocker.patch.object(self.process.frogpilot_api, "register", return_value=True)

    assert self.park() == []

    self.process.register()

    assert self.park(204) == [{}]

  def test_call_limit(self):
    assert len(self.check_in(*[ASK_FOR_STATS] * 4)) == 3

  @pytest.mark.parametrize("answer, logged", ((KeyError, True), (RuntimeError, False), (requests.ConnectionError, False), ({}, False)))
  def test_errors(self, answer, logged):
    assert self.check_in(answer) == [{}]
    assert self.exception.called == logged
    assert self.check_in(204) == [{}]

  def test_fresh_connection(self):
    close = self.mocker.patch.object(self.process.frogpilot_api.session, "close")
    self.before_last_answer.side_effect = close.assert_called_once_with

    self.check_in(204)

    self.exception.assert_not_called()

  def test_move(self):
    self.set_stats(LateralTime=1.2345)

    assert self.check_in(ASK_FOR_STATS, NEW_STATS, 500) == [{}, {"move": {"stats": {"LateralTime": 1.23}}}, {"move": {"done": "move"}}]
    assert self.get_stats() == {"FrogPilotDrives": 9, "StatsMoveId": "move"}
    assert Params(frogpilot_paths.settings_copy_dir()).get("FrogPilotStats") == self.params.get("FrogPilotStats")

    self.restart()

    assert self.check_in(ASK_FOR_STATS, 204) == [{"move": {"done": "move"}}, {"move": {"stats": {"FrogPilotDrives": 9}}}]

  def test_move_after_reset(self):
    self.set_stats(FrogPilotDrives=3)
    self.before_last_answer.side_effect = self.set_stats

    assert self.check_in(ASK_FOR_STATS, NEW_STATS) == [{}, {"move": {"stats": {"FrogPilotDrives": 3}}}]
    assert self.get_stats() == {}

  def test_move_at_drive_start(self):
    def start_drive_and_put(key, value):
      self.step(started=True)
      self.params.put(key, value)

    self.process.check_in.params = self.mocker.Mock(wraps=self.params)
    self.process.check_in.params.put.side_effect = start_drive_and_put

    self.check_in(ASK_FOR_STATS, NEW_STATS, 204)
    self.drive()

    stats = self.get_stats()

    assert (stats["FrogPilotDrives"], stats["StatsMoveId"]) == (9, "move")

  def test_move_in_drive(self):
    drive_started = threading.Event()

    def start_drive():
      self.step(started=True)
      drive_started.set()

    self.set_stats(FrogPilotDrives=3)
    self.answers = [ASK_FOR_STATS, NEW_STATS]
    self.before_last_answer.side_effect = start_drive
    self.process.check_in.due = True

    self.step()
    assert drive_started.wait(10)
    self.end_drive()

    assert len(self.get_sent()) == 2
    assert self.get_stats()["FrogPilotDrives"] == 3

  def test_one_at_a_time(self):
    still_alone = []

    def come_due():
      self.process.check_in.due = True
      self.step()

      still_alone.append(self.process.check_in.thread is threading.current_thread())

    self.before_last_answer.side_effect = come_due
    self.check_in(204)

    assert still_alone == [True]

    self.before_last_answer.side_effect = None

    assert self.park(204) == [{}]

  def test_sharing(self):
    self.params.put("NearestCity", json.dumps({"country": "Antarctica"}))
    self.set_stats(FrogPilotDrives=3, LateralTime=12.3456, PersonalityTimes={"Relaxed": 3.1415}, StatsMoveId="move")

    move = {"done": "move"}

    assert self.check_in(204) == [{"move": move}]
    assert self.request.call_args.args[:2] == ("POST", "check-in")

    self.params.put_bool("ShareFrogPilotData", False)

    assert self.check_in(204) == [{"move": move, "stats": None}]

    self.params.put_bool("ShareFrogPilotData", True)

    toggles = frogpilot_variables.compute_toggles(self.params)
    for key in ["applies", "holds_one_speed", "stats"]:
      del toggles[key]

    stats = {
      "country": "Antarctica",
      "driving": {
        "FrogPilotDrives": 3,
        "LateralTime": 12.35,
        "PersonalityTimes": {"Relaxed": 3.14},
      },
      "toggles": toggles,
    }

    assert self.check_in(204) == [{"move": move, "stats": stats}]

    self.params.put("CarParamsPersistent", car.CarParams.new_message(carFingerprint="HONDA_CIVIC", carName="honda").to_bytes())

    assert self.check_in(204) == [{"move": move, "stats": stats | {"brand": "honda", "car": "HONDA_CIVIC"}}]

  def test_sharing_changed(self):
    pm = messaging.PubMaster(["frogpilotUIRequest"])
    self.step()  # a subscriber misses the first message from a new sender

    for sharing, calls in ((True, 1), (True, 0), (False, 1)):
      self.params.put_bool("ShareFrogPilotData", sharing)
      pm.send("frogpilotUIRequest", messaging.new_message("frogpilotUIRequest"))

      assert len(self.park(204)) == calls, sharing

  def test_waits(self):
    self.answers = [204]
    self.process.check_in.due = True

    for network, started, sent in (("none", False, []), ("wifi", True, []), ("cell4G", False, [{}]), ("cell4G", False, [])):
      self.process.check_in.step(log.DeviceState.new_message(networkType=network, started=started))

      assert self.get_sent() == sent, (network, started)


class TestNearestCity:
  @pytest.mark.parametrize("place, names", (
    (OLD_FAITHFUL, {"city": "Casper", "country": "United States", "state": "Wyoming"}),
    (SOUTHERNMOST_POINT_BUOY, {"city": "Homestead", "country": "United States", "state": "Florida"}),
    (VATICAN_CITY, {"city": "Vatican City", "country": "Vatican"}),
    (VOSTOK_STATION, {"country": "Antarctica"}),
  ))
  def test_places(self, place, names):
    assert frogpilot_check_in.get_nearest_city(*place) == names
