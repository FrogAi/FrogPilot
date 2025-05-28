import itertools
import queue

import cereal.messaging as messaging

from cereal import log
from cereal.services import SERVICE_LIST
from openpilot.common.params import Params
from openpilot.system.hardware import hardwared
from openpilot.system.version import terms_version, training_version

REQUEST_FRAME = 22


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
