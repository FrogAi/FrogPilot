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
  def test_request(self, mocker):
    params = Params()
    params.put("CompletedTrainingVersion", training_version)
    params.put("HasAcceptedTerms", terms_version)

    panda_states = messaging.new_message("pandaStates", 1)
    panda_states.pandaStates[0].ignitionLine = True
    panda_states.pandaStates[0].pandaType = log.PandaState.PandaType.tres

    sent = [(0, False)]

    def update(sm, timeout):
      self.frame = sm.frame + 1

      if self.frame == REQUEST_FRAME:
        params.put_bool("OnroadCycleRequested", True)

      sm.update_msgs(self.frame / SERVICE_LIST["pandaStates"].frequency, [panda_states.as_reader()])

    def send(service, msg):
      sent.append((self.frame, msg.deviceState.started))

    mocker.patch.object(messaging, "PubMaster").return_value.send.side_effect = send
    mocker.patch.object(messaging.SubMaster, "update", autospec=True, side_effect=update)

    end_event = mocker.Mock()
    end_event.is_set.side_effect = [False] * 40 + [True]
    hardwared.hardware_thread(end_event, queue.Queue())

    changes = [(frame, started) for (_, previous), (frame, started) in itertools.pairwise(sent) if started != previous]

    assert changes == [(10, True), (22, False), (32, True)]
    assert not params.get_bool("OnroadCycleRequested")
