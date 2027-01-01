import queue
import threading

import openpilot.cereal.messaging as messaging

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.common.timeout import Timeout
from openpilot.common.version import terms_version, training_version
from openpilot.system.athena.registration import UNREGISTERED_DONGLE_ID
from openpilot.system.hardware import hardwared


class TestHardwared(OpenpilotTestCase):
  def test_refused_device(self, mocker):
    params = Params()
    params.put("CompletedTrainingVersion", training_version, block=True)
    params.put("DongleId", UNREGISTERED_DONGLE_ID, block=True)
    params.put("HasAcceptedTerms", terms_version, block=True)

    # comma's own version doesn't let such a device drive, and doesn't check that on a PC
    mocker.patch.object(hardwared, "PC", False, create=True)

    end_event = threading.Event()

    pm = messaging.PubMaster(["pandaStates"])
    sm = messaging.SubMaster(["deviceState"])

    thread = threading.Thread(target=hardwared.hardware_thread, args=(end_event, queue.Queue()))
    thread.start()
    self.addCleanup(thread.join)
    self.addCleanup(end_event.set)

    msg = messaging.new_message("pandaStates", 1)
    msg.pandaStates[0].ignitionLine = True
    msg.pandaStates[0].pandaType = "tres"
    dat = msg.to_bytes()

    with Timeout(10, "the drive never started"):
      while not sm["deviceState"].started:
        pm.send("pandaStates", dat)
        sm.update(100)
