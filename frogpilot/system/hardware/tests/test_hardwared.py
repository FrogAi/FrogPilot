import itertools
import pytest
import queue
import time

import cereal.messaging as messaging

from cereal import log
from cereal.services import SERVICE_LIST
from openpilot.common.params import Params
from openpilot.common.realtime import DT_HW
from openpilot.system.hardware import hardwared
from openpilot.system.version import terms_version, training_version

REQUEST_FRAME = 22


class TestFanSpeed:
  @pytest.mark.parametrize("ignition,expected_fan_speed", [(True, 100), (False, 0)])
  def test_too_hot(self, mocker, ignition, expected_fan_speed):
    panda_states = messaging.new_message("pandaStates", 1, valid=True)
    panda_states.pandaStates[0].ignitionLine = ignition
    panda_states.pandaStates[0].pandaType = "dos"

    mocker.patch.object(hardwared, "read_tz", return_value=90 * hardwared.HARDWARE.get_thermal_config().cpu[1])
    mocker.patch.object(messaging.SubMaster, "update", autospec=True,
                        side_effect=lambda sm, timeout: sm.update_msgs(time.monotonic(), [panda_states.as_reader()]))
    send = mocker.patch.object(messaging.PubMaster, "send")

    end_event = mocker.Mock()
    end_event.is_set.side_effect = [False, True]
    hardwared.hardware_thread(end_event, queue.Queue())

    assert send.call_args.args[1].deviceState.fanSpeedPercentDesired == expected_fan_speed


class TestModemRestart:
  @pytest.mark.parametrize("versions,expected_restarts", [
    (["version"] * 3 + [None] * 5, [7]),
    (["version", None] * 10, []),
    ([None] * 20, [4, 8, 12]),
  ], ids=["lost during a drive", "misses now and then", "never there"])
  def test_modem_restart(self, mocker, versions, expected_restarts):
    hardware = mocker.patch.object(hardwared, "HARDWARE")
    hardware.get_modem_data_usage.return_value = (0, 0)
    hardware.get_modem_version.side_effect = lambda: versions[hardware.get_network_type.call_count - 1]

    mocker.patch.object(hardwared, "AGNOS", True)
    mocker.patch.object(hardwared, "time")

    restarts = []
    mocker.patch.object(hardwared.os, "system", side_effect=lambda command: restarts.append(hardware.get_network_type.call_count))

    end_event = mocker.Mock()
    end_event.is_set.side_effect = [False] * int(10 / DT_HW) * len(versions) + [True]
    hardwared.hw_state_thread(end_event, queue.Queue(maxsize=1))

    assert restarts == expected_restarts


class TestNetworkMetered:
  def test_saved_on_change(self, mocker):
    hw_queue = queue.Queue()
    for metered in (False, False, True):
      hw_queue.put(hardwared.HardwareState("wifi", None, "good", {}, metered, [], []))

    params = mocker.patch.object(hardwared, "Params", return_value=mocker.Mock(wraps=Params())).return_value
    mocker.patch.object(messaging, "PubMaster")
    mocker.patch.object(messaging.SubMaster, "update", autospec=True, side_effect=lambda sm, timeout: setattr(sm, "frame", 0))

    end_event = mocker.Mock()
    end_event.is_set.side_effect = [False] * 3 + [True]
    hardwared.hardware_thread(end_event, hw_queue)

    assert params.put_bool_nonblocking.mock_calls == [mocker.call("NetworkMetered", False), mocker.call("NetworkMetered", True)]


class TestOnroadCycle:
  @pytest.mark.parametrize("ignition, controls_ready, car_messages, standstill, engaged, expected, waits", [
    (False, True, "silent", False, False, [], False),
    (True, False, "invalid", False, False, [(10, True), (22, False), (32, True)], False),
    (True, True, "invalid", True, False, [(10, True)], True),
    (True, True, "silent", True, False, [(10, True)], True),
    (True, True, "valid", False, False, [(10, True)], True),
    (True, True, "valid", True, False, [(10, True), (22, False), (32, True)], False),
    (True, True, "valid", True, True, [(10, True)], True),
  ])
  def test_request(self, ignition, controls_ready, car_messages, standstill, engaged, expected, waits, mocker):
    params = Params()
    params.put("CompletedTrainingVersion", training_version)
    params.put_bool("ControlsReady", controls_ready)
    params.put("HasAcceptedTerms", terms_version)

    car_state = messaging.new_message("carState", valid=car_messages != "invalid")
    car_state.carState.standstill = standstill

    controls_state = messaging.new_message("controlsState")
    controls_state.controlsState.enabled = engaged

    panda_states = messaging.new_message("pandaStates", 1)
    panda_states.pandaStates[0].ignitionLine = ignition
    panda_states.pandaStates[0].pandaType = log.PandaState.PandaType.tres

    sent = [(0, False)]

    def update(sm, timeout):
      self.frame = sm.frame + 1

      if self.frame == REQUEST_FRAME:
        params.put_bool("OnroadCycleRequested", True)

      messages = [controls_state.as_reader(), panda_states.as_reader()]

      # A silent car stopped sending after its first message
      if car_messages != "silent" or self.frame == 0:
        messages.append(car_state.as_reader())

      sm.update_msgs(self.frame / SERVICE_LIST["pandaStates"].frequency, messages)

    def send(service, msg):
      sent.append((self.frame, msg.deviceState.started))

    mocker.patch.object(messaging, "PubMaster").return_value.send.side_effect = send
    mocker.patch.object(messaging.SubMaster, "update", autospec=True, side_effect=update)

    end_event = mocker.Mock()
    end_event.is_set.side_effect = [False] * 40 + [True]
    hardwared.hardware_thread(end_event, queue.Queue())

    changes = [(frame, started) for (_, previous), (frame, started) in itertools.pairwise(sent) if started != previous]

    assert changes == expected
    assert params.get_bool("OnroadCycleRequested") == waits


class TestStatusPacket:
  def test_location_while_paused(self, mocker):
    params = Params()

    gps_location = messaging.new_message("gpsLocationExternal", valid=True)
    panda_states = messaging.new_message("pandaStates", 1, valid=True)

    event = mocker.patch.object(hardwared.cloudlog, "event")
    mocker.patch.object(messaging, "PubMaster")
    mocker.patch.object(messaging.SubMaster, "update", autospec=True,
                        side_effect=lambda sm, timeout: sm.update_msgs(time.monotonic(), [gps_location.as_reader(), panda_states.as_reader()]))

    for no_uploads, only_while_driving, located in ((False, False, True), (True, False, False), (True, True, True)):
      params.put_bool("DisableOnroadUploads", only_while_driving)
      params.put_bool("NoUploads", no_uploads)

      hw_queue = queue.Queue()
      hw_queue.put(hardwared.HardwareState("cell4G", {"extra": "cell tower"}, "good", {}, False, [], []))

      end_event = mocker.Mock()
      end_event.is_set.side_effect = [False, True]
      hardwared.hardware_thread(end_event, hw_queue)

      packet = [call.kwargs for call in event.call_args_list if call.args == ("STATUS_PACKET",)][-1]
      assert ("networkInfo" in packet["deviceState"]["deviceState"]) == located, (no_uploads, only_while_driving)
      assert (packet["location"] is not None) == located, (no_uploads, only_while_driving)
