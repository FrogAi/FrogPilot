import io
import json
import requests
import threading

import openpilot.cereal.messaging as messaging

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.test import Mocker, OpenpilotTestCase

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_stats, frogpilot_variables
from openpilot.frogpilot.system import frogpilot_check_in, frogpilotd

ASK_FOR_STATS = {"move": {}}
NEW_STATS = {"move": {"id": "move", "stats": {"FrogPilotDrives": 9}}}

COLOSSEUM = (41.8902, 12.4922)
OLD_FAITHFUL = (44.4605, -110.8281)
SOUTHERNMOST_POINT_BUOY = (24.5465, -81.7975)
SPACE_NEEDLE = (47.6205, -122.3493)
VATICAN_CITY = (41.9029, 12.4534)
VOSTOK_STATION = (-78.4645, 106.8339)


class TestFrogPilotCheckIn(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.answers = []
    self.sent = []

    self.mocker = Mocker(self.addCleanup)

    self.before_last_answer = self.mocker.Mock()
    self.exception = self.mocker.patch.object(frogpilot_check_in.cloudlog, "exception")

    self.params = Params()

    self.pm = messaging.PubMaster(["deviceState", "gpsLocation"])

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

  def drive(self, *locations):
    self.step(started=True)

    for (latitude, longitude), has_fix in locations:
      gps_location = messaging.new_message("gpsLocation")
      gps_location.gpsLocation.hasFix = has_fix
      gps_location.gpsLocation.latitude = latitude
      gps_location.gpsLocation.longitude = longitude
      self.pm.send("gpsLocation", gps_location)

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

  def park(self, *answers):
    self.answers = list(answers)
    self.step()

    return self.get_sent()

  def restart(self):
    self.process = frogpilotd.FrogPilotD()

    self.request = self.mocker.patch.object(self.process.frogpilot_api, "request", side_effect=self.answer)

  def set_stats(self, **stats):
    self.params.put("FrogPilotStats", stats, block=True)

  def step(self, network="wifi", started=False):
    device_state = messaging.new_message("deviceState")
    device_state.deviceState.networkType = network
    device_state.deviceState.started = started
    self.pm.send("deviceState", device_state)

    self.process.step()

  def test_after_drive(self):
    for sharing, drives in (
      (True, [[(COLOSSEUM, True), (SPACE_NEEDLE, True), (COLOSSEUM, False)], [(COLOSSEUM, False)]]),
      (False, [[(COLOSSEUM, True)]]),
    ):
      with self.subTest(sharing=sharing):
        self.params.put_bool("ShareFrogPilotData", sharing, block=True)

        for locations in drives:
          self.drive(*locations)

        assert len(self.park(204)) == 1
        assert self.params.get("NearestCity") == {"city": "Seattle", "country": "United States", "state": "Washington"}

  def test_at_start(self):
    self.mocker.patch.object(frogpilotd, "system_time_valid", return_value=True)
    self.mocker.patch.object(self.process.frogpilot_api, "register", return_value=True)

    assert self.park() == []

    self.process.register()

    assert self.park(204) == [{}]

  def test_call_limit(self):
    assert len(self.check_in(*[ASK_FOR_STATS] * 4)) == 3

  def test_errors(self):
    for answer, logged in ((KeyError, True), (RuntimeError, False), (requests.ConnectionError, False), ({}, False)):
      with self.subTest(answer=answer):
        self.exception.reset_mock()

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
    assert self.params.get("FrogPilotStats") == {"FrogPilotDrives": 9, "StatsMoveId": "move"}
    assert Params(frogpilot_paths.settings_copy_dir()).get("FrogPilotStats") == {"FrogPilotDrives": 9, "StatsMoveId": "move"}

    self.restart()

    assert self.check_in(ASK_FOR_STATS, 204) == [{"move": {"done": "move"}}, {"move": {"stats": {"FrogPilotDrives": 9}}}]

  def test_move_after_reset(self):
    self.set_stats(FrogPilotDrives=3)
    self.before_last_answer.side_effect = lambda: frogpilot_stats.reset(self.params)

    assert self.check_in(ASK_FOR_STATS, NEW_STATS) == [{}, {"move": {"stats": {"FrogPilotDrives": 3}}}]
    assert self.params.get("FrogPilotStats") == {}

  def test_move_at_drive_start(self):
    put = self.process.params.put

    def start_drive_and_put(*args, **kwargs):
      patched_put.side_effect = put
      self.step(started=True)
      put(*args, **kwargs)

    patched_put = self.mocker.patch.object(self.process.params, "put", side_effect=start_drive_and_put)

    self.check_in(ASK_FOR_STATS, NEW_STATS, 204)
    self.drive()

    stats = self.params.get("FrogPilotStats")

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
    assert self.params.get("FrogPilotStats")["FrogPilotDrives"] == 3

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
    self.params.put("NearestCity", {"country": "Antarctica"}, block=True)
    self.set_stats(FrogPilotDrives=3, LateralTime=12.3456, PersonalityTimes={"Relaxed": 3.1415}, StatsMoveId="move")

    move = {"done": "move"}

    assert self.check_in(204) == [{"move": move}]
    assert self.request.call_args.args[:2] == ("POST", "check-in")

    self.params.put_bool("ShareFrogPilotData", False, block=True)

    assert self.check_in(204) == [{"move": move, "stats": None}]

    self.params.put_bool("ShareFrogPilotData", True, block=True)

    toggles = frogpilot_variables.compute_toggles(self.params)
    del toggles["applies"]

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

    self.params.put("CarParamsPersistent", car.CarParams.new_message(brand="honda", carFingerprint="HONDA_CIVIC").to_bytes(), block=True)

    assert self.check_in(204) == [{"move": move, "stats": stats | {"brand": "honda", "car": "HONDA_CIVIC"}}]

  def test_sharing_changed(self):
    pm = messaging.PubMaster(["frogpilotUIRequest"])
    self.step()  # a subscriber misses the first message from a new sender

    for sharing, calls in ((True, 1), (True, 0), (False, 1)):
      self.params.put_bool("ShareFrogPilotData", sharing, block=True)
      pm.send("frogpilotUIRequest", messaging.new_message("frogpilotUIRequest"))

      assert len(self.park(204)) == calls, sharing

  def test_testing_branch(self):
    pm = messaging.PubMaster(["frogpilotUIRequest"])
    self.step()  # a subscriber misses the first message from a new sender

    for answer, sent_on_close in ((None, ["Seattle"]), (False, ["Seattle"]), (True, [])):
      with self.subTest(answer=answer):
        self.params.remove("NearestCity")
        self.params.remove("SeenDescriptions")

        if answer is not None:
          self.params.put_bool("ShareFrogPilotData", answer, block=True)

        self.params.put("GitBranch", "FrogPilot-Testing", block=True)
        self.drive((SPACE_NEEDLE, True))

        assert bool(self.park(204)[0].get("stats")) == (answer is True)
        assert bool(self.params.get("NearestCity")) == (answer is True)

        self.params.put("SeenDescriptions", [frogpilot_variables.SHARE_DATA_NOTICE_NAME], block=True)
        pm.send("frogpilotUIRequest", messaging.new_message("frogpilotUIRequest"))

        assert [body["stats"]["city"] for body in self.park(204)] == sent_on_close

        self.params.put("GitBranch", "FrogPilot-Staging", block=True)
        self.drive((VATICAN_CITY, True))

        assert bool(self.park(204)[0].get("stats")) == (answer is True)
        assert (self.params.get("NearestCity")["city"] == "Vatican City") == (answer is True)

  def test_waits(self):
    self.answers = [204]
    self.process.check_in.due = True

    for network, started, sent in (("none", False, []), ("wifi", True, []), ("cell4G", False, [{}]), ("cell4G", False, [])):
      self.process.check_in.step(log.DeviceState.new_message(networkType=network, started=started))

      assert self.get_sent() == sent, (network, started)


class TestNearestCity(OpenpilotTestCase):
  def test_places(self):
    for place, names in (
      (OLD_FAITHFUL, {"city": "Casper", "country": "United States", "state": "Wyoming"}),
      (SOUTHERNMOST_POINT_BUOY, {"city": "Homestead", "country": "United States", "state": "Florida"}),
      (VATICAN_CITY, {"city": "Vatican City", "country": "Vatican"}),
      (VOSTOK_STATION, {"country": "Antarctica"}),
    ):
      with self.subTest(place=place):
        assert frogpilot_check_in.get_nearest_city(*place) == names
