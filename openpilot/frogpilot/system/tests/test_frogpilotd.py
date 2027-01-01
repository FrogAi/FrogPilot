import json
import multiprocessing
import requests
import signal

import openpilot.cereal.messaging as messaging

from cryptography.hazmat.primitives.asymmetric import ec

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.params import Params
from openpilot.common.test import Mocker, OpenpilotTestCase
from openpilot.selfdrive.car.cruise import V_CRUISE_UNSET
from openpilot.selfdrive.selfdrived.state import ACTIVE_STATES, ENABLED_STATES, State
from openpilot.system.manager.process import ensure_running
from openpilot.system.manager.process_config import managed_processes

from openpilot.frogpilot.common import frogpilot_api, frogpilot_paths, frogpilot_stats, frogpilot_variables
from openpilot.frogpilot.common.tests.test_frogpilot_api import key_pair
from openpilot.frogpilot.system import frogpilotd


def device_state(started):
  msg = messaging.new_message("deviceState")
  msg.deviceState.started = started

  return "deviceState", msg.to_bytes()


class TestDriveStats(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.params = Params()

    self.pm = messaging.PubMaster(["carControl", "carState", "deviceState", "selfdriveState"])

    self.process = frogpilotd.FrogPilotD()

    mocker = Mocker(self.addCleanup)

    self.clock = mocker.patch.object(frogpilot_stats, "time")
    self.clock.gmtime.return_value.tm_mon = 12
    self.clock.monotonic.return_value = 0.0
    self.system_time_valid = mocker.patch.object(frogpilot_stats, "system_time_valid", return_value=True)

    put = self.process.params.put
    mocker.patch.object(self.process.params, "put", side_effect=lambda key, value, block=False: put(key, value, block=True))

  def drive(self, seconds, state=State.enabled, accel=0.0, alert="", gear="drive", lead=False, left_blinker=False, right_blinker=False,
            steering_angle=0.0, v_cruise=104.6, v_ego=10.0):
    for _ in range(seconds):
      self.clock.monotonic.return_value += 1

      car_control = messaging.new_message("carControl")
      car_control.carControl.actuators.accel = accel
      car_control.carControl.hudControl.leadVisible = lead
      car_control.carControl.latActive = state in ACTIVE_STATES
      car_control.carControl.longActive = state == State.enabled
      self.pm.send("carControl", car_control)

      car_state = messaging.new_message("carState")
      car_state.carState.gearShifter = gear
      car_state.carState.leftBlinker = left_blinker
      car_state.carState.rightBlinker = right_blinker
      car_state.carState.standstill = v_ego == 0
      car_state.carState.steeringAngleDeg = steering_angle
      car_state.carState.vCruiseCluster = v_cruise
      car_state.carState.vEgo = v_ego
      self.pm.send("carState", car_state)

      selfdrive_state = messaging.new_message("selfdriveState")
      selfdrive_state.selfdriveState.active = state in ACTIVE_STATES
      selfdrive_state.selfdriveState.alertType = alert
      selfdrive_state.selfdriveState.enabled = state in ENABLED_STATES
      selfdrive_state.selfdriveState.personality = "relaxed"
      selfdrive_state.selfdriveState.state = state
      self.pm.send("selfdriveState", selfdrive_state)

      self.process.step()

  def set_started(self, started):
    self.pm.send(*device_state(started))
    self.process.step()

  def test_counts(self):
    for seconds, state, drives in (
      (49, State.enabled, 0),
      (50, State.enabled, 1),
      (50, State.disabled, 0),
      (60, State.enabled, 1),
    ):
      self.params.remove("FrogPilotStats")

      self.set_started(True)
      self.drive(seconds, state)
      self.drive(10, State.disabled, v_ego=-1.0)
      self.set_started(False)

      stats = self.params.get("FrogPilotStats")

      assert (stats["FrogPilotDrives"], stats["FrogPilotMeters"], stats["FrogPilotSeconds"]) == (drives, seconds * 10, seconds + 10), (seconds, state)

  def test_largest(self):
    for stored, distance, accel in (
      (1.0, 300, 1.5),
      (1000.0, 1000, 1000),
    ):
      self.params.put("FrogPilotStats", {"LongestDistanceWithoutOverride": stored, "MaxAcceleration": stored}, block=True)

      self.set_started(True)
      self.drive(30, accel=1.5)
      self.drive(5, State.overriding, accel=2.0)
      self.drive(20, accel=0.5)
      self.set_started(False)

      stats = self.params.get("FrogPilotStats")

      assert (stats["LongestDistanceWithoutOverride"], stats["MaxAcceleration"]) == (distance, accel), stored

  def test_last_drive(self):
    self.set_started(True)
    self.drive(10, accel=1.5, alert="fcw/permanent")
    self.set_started(False)

    stats = self.params.get("FrogPilotStats")

    self.set_started(True)
    self.clock.monotonic.return_value += 5
    self.pm.send("carState", messaging.new_message("carState"))
    self.process.step()
    self.set_started(False)

    assert self.params.get("FrogPilotStats") == stats | {"FrogPilotSeconds": 15}

  def test_new_month(self):
    for clock_valid, meters, month in (
      (False, 600, 11),
      (True, 100, 12),
    ):
      self.params.put("FrogPilotStats", {"CurrentMonthsMeters": 500, "Month": 11}, block=True)
      self.system_time_valid.return_value = clock_valid

      self.set_started(True)
      self.drive(10)
      self.set_started(False)

      stats = self.params.get("FrogPilotStats")

      assert (stats["CurrentMonthsMeters"], stats["Month"]) == (meters, month), clock_valid

  def test_openpilot_on(self):
    self.set_started(True)
    self.drive(10, State.disabled, v_ego=0.0)
    self.drive(5, State.preEnabled)
    self.drive(5, State.disabled)
    self.drive(5, State.preEnabled)
    self.drive(20, alert="steerSaturated/warning")
    self.drive(5, State.overriding, alert="fcw/permanent")
    self.drive(30)
    self.drive(5, State.disabled)
    self.set_started(False)

    assert self.params.get("FrogPilotStats").items() >= {
      "CruiseSpeedTimes": {"29.06": 65},
      "Disengages": 1,
      "Engages": 1,
      "LateralTime": 55,
      "LongitudinalTime": 50,
      "Overrides": 1,
      "OverrideTime": 25,
      "PersonalityTimes": {"Relaxed": 50},
      "RoadTrackedTime": 85,
      "StandstillTime": 10,
      "TotalEvents": {"fcw": 1},
      "TrackedTime": 85,
    }.items()

  def test_power_cut(self):
    self.set_started(True)
    self.drive(230)

    assert self.params.get("FrogPilotStats")["FrogPilotSeconds"] >= 230 - 60

  def test_road(self):
    for key, steps, amount in (
      ("FullStops", [{"v_ego": v_ego} for v_ego in (0, 1, 4, 0, 4, 0, 4, 0, -5, 0)], 2),
      ("LeadTime", [{"lead": True}, {"lead": True, "v_ego": 0}, {}], 1),
      ("ReverseMeters", [{"gear": "reverse", "v_ego": -3}, {"gear": "reverse", "v_ego": 3}, {}], 6),
      ("SteeringWheelTurns", [{"steering_angle": steering_angle} for steering_angle in (90, 90.9, 90, 90.9, 269, 270, 90)], 1),
      ("TurnSignalTime", [{"left_blinker": True}, {"right_blinker": True}, {"left_blinker": True, "right_blinker": True}, {}], 2),
    ):
      self.params.remove("FrogPilotStats")

      self.set_started(True)

      for step in steps:
        self.drive(1, **step)

      self.set_started(False)

      assert self.params.get("FrogPilotStats")[key] == amount, key

  def test_set_speed_limits(self):
    for v_cruise, times in (
      (-1, None),
      (180, {"40.28": 10}),
      (V_CRUISE_UNSET, None),
    ):
      self.params.remove("FrogPilotStats")

      self.set_started(True)
      self.drive(10, v_cruise=v_cruise)
      self.set_started(False)

      assert self.params.get("FrogPilotStats").get("CruiseSpeedTimes") == times, v_cruise

  def test_settings_copy(self):
    self.set_started(True)
    self.drive(10)
    self.set_started(False)

    assert Params(frogpilot_paths.settings_copy_dir()).get("FrogPilotStats") == self.params.get("FrogPilotStats")

  def test_unknown_counts(self):
    self.params.put("FrogPilotStats", {"FrogPilotDrives": 2, "LaterCount": 5, "PersonalityTimes": {"Later": 7}, "StatsMoveId": "move"}, block=True)

    self.set_started(True)
    self.drive(60)
    self.set_started(False)

    stats = self.params.get("FrogPilotStats")

    assert (stats["FrogPilotDrives"], stats["LaterCount"], stats["StatsMoveId"]) == (3, 5, "move")
    assert stats["PersonalityTimes"] == {"Later": 7, "Relaxed": 60}


class TestFrogPilotD(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.process = frogpilotd.FrogPilotD()
    self.process.sm.data["deviceState"] = log.DeviceState.new_message(networkType="wifi")

    mocker = Mocker(self.addCleanup)

    self.system_time_valid = mocker.patch.object(frogpilotd, "system_time_valid", return_value=True)

  def test_managed_process(self, mocker):
    process = managed_processes["frogpilotd"]

    sign_ups = multiprocessing.Semaphore(0)
    steps = multiprocessing.Semaphore(0)

    mocker.patch.object(frogpilotd.FrogPilotD, "register", side_effect=sign_ups.release)
    mocker.patch.object(frogpilotd.FrogPilotD, "step", side_effect=steps.release)

    signal.signal(signal.SIGINT, signal.default_int_handler)  # the process would inherit the one a screen test leaves behind

    ensure_running({"frogpilotd": process}.values(), False, Params(), car.CarParams.new_message())

    assert sign_ups.acquire(timeout=10)
    assert steps.acquire(timeout=10)
    assert process.stop() == 0

  def test_retry(self, mocker):
    clock = mocker.patch.object(frogpilotd, "time")
    clock.monotonic.return_value = 1000.0

    register = mocker.patch.object(self.process.frogpilot_api, "register")
    register.side_effect = [requests.ConnectionError, requests.exceptions.ChunkedEncodingError, requests.Timeout, False, False, False, False, True]

    self.process.register()

    assert [call.args[0] for call in clock.sleep.call_args_list] == [60, 2 * 60, 4 * 60, 8 * 60, 16 * 60, 32 * 60, 60 * 60]

  def test_settings_copy(self, mocker):
    params = Params()
    params.put("GithubSshKeys", "key", block=True)
    params.put("GithubUsername", "frog", block=True)
    params.put("GsmApn", "apn", block=True)

    params_copy = self.process.params_copy
    put = mocker.patch.object(params_copy, "put", wraps=params_copy.put)

    pm = messaging.PubMaster(["frogpilotUIRequest"])
    self.process.step()  # a subscriber misses the first message from a new sender

    pm.send("frogpilotUIRequest", messaging.new_message("frogpilotUIRequest"))
    self.process.step()

    assert params_copy.get("GithubSshKeys") == "key"

    params.put("GithubUsername", "toad", block=True)
    params.remove("GithubSshKeys")
    put.reset_mock()

    pm.send("frogpilotUIRequest", messaging.new_message("frogpilotUIRequest"))
    self.process.step()

    assert params_copy.get("GithubSshKeys") is None
    assert params_copy.get("GithubUsername") == "toad"
    put.assert_called_once()

  def test_toggles_at_start(self):
    sm = messaging.SubMaster(["frogpilotToggles"])

    self.process.step()
    sm.update(0)

    assert json.loads(sm["frogpilotToggles"].toggles) == frogpilot_variables.compute_toggles(Params())

  def test_toggles_updates(self, mocker):
    car_params = ("carParams", messaging.new_message("carParams").to_bytes())
    offroad = device_state(False)
    onroad = device_state(True)
    request = ("frogpilotUIRequest", messaging.new_message("frogpilotUIRequest").to_bytes())

    compute_toggles = mocker.patch.object(frogpilot_variables, "compute_toggles", return_value={"lock_doors_timer": 0, "share_frogpilot_data": True})

    pm = messaging.PubMaster(["carParams", "deviceState", "frogpilotUIRequest"])
    sock = messaging.sub_sock("frogpilotToggles")

    self.process.step()
    messaging.drain_sock(sock)

    for index, (msg, updated) in enumerate((
      (offroad, False),
      (request, True),
      (onroad, True),
      (car_params, True),
      (car_params, False),
      (offroad, True),
    )):
      compute_toggles.reset_mock()

      pm.send(*msg)
      self.process.step()

      assert compute_toggles.called == updated, index
      assert len(messaging.drain_sock(sock)) == updated, index

    for _ in range(10):
      self.process.step()

    assert len(messaging.drain_sock(sock)) == 1

  def test_told_to_wait(self, mocker):
    mocker.patch.object(frogpilot_api, "get_key_pair", return_value=key_pair("ES256", ec.generate_private_key(ec.SECP256R1())))
    mocker.patch.object(frogpilot_api, "system_time_valid", return_value=True)
    mocker.patch.object(frogpilot_api.time, "monotonic", return_value=1000.0)
    mocker.patch.object(self.process.frogpilot_api, "send", side_effect=[mocker.Mock(headers={"Retry-After": "90"}, status_code=409),
                                                                         mocker.Mock(headers={}, status_code=409)])
    clock = mocker.patch.object(frogpilotd, "time")
    clock.monotonic.return_value = 1000.0

    self.process.register()

    clock.sleep.assert_called_once_with(90)

  def test_unexpected_answer(self, mocker):
    exception = mocker.patch.object(frogpilotd.cloudlog, "exception")
    register = mocker.patch.object(self.process.frogpilot_api, "register", side_effect=[KeyError, True])

    self.process.register()

    exception.assert_called_once()
    register.assert_called_once_with()

  def test_waits_for_clock_and_network(self, mocker):
    register = mocker.patch.object(self.process.frogpilot_api, "register")
    sleep = mocker.patch.object(frogpilotd, "time").sleep

    for case, networks, clocks in (("network", ["none", "wifi"], [True]), ("clock", ["wifi", "wifi"], [False, True])):
      with self.subTest(case):
        self.process.sm.data["deviceState"].networkType = networks[0]
        self.system_time_valid.side_effect = clocks
        register.reset_mock()
        sleep.reset_mock()
        sleep.side_effect = lambda _, network=networks[1]: setattr(self.process.sm.data["deviceState"], "networkType", network)

        self.process.register()

        sleep.assert_called_once_with(1)
        register.assert_called_once_with()
