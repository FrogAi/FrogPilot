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
  def setUp(self):
    super().setUp()

    params = Params()
    params.put("CompletedTrainingVersion", training_version, block=True)
    params.put("HasAcceptedTerms", terms_version, block=True)

  def start_drive(self):
    end_event = threading.Event()

    pm = messaging.PubMaster(["gpsLocationExternal", "pandaStates"])
    sm = messaging.SubMaster(["deviceState"])

    hw_queue = queue.Queue()
    hw_queue.put(hardwared.HardwareState(modem_temps=[], network_info={"extra": "cell tower"}, network_metered=False, network_stats={},
                                         network_strength="good", network_type="cell4G", usb_state=[]))

    thread = threading.Thread(target=hardwared.hardware_thread, args=(end_event, hw_queue))
    thread.start()

    msg = messaging.new_message("pandaStates", 1)
    msg.pandaStates[0].ignitionLine = True
    msg.pandaStates[0].pandaType = "tres"
    dat = msg.to_bytes()

    try:
      with Timeout(10, "the drive never started"):
        while not sm["deviceState"].started:
          pm.send("gpsLocationExternal", messaging.new_message("gpsLocationExternal", valid=True))
          pm.send("pandaStates", dat)
          sm.update(100)
    finally:
      end_event.set()
      thread.join()

  def test_location_while_paused(self, mocker):
    params = Params()

    event = mocker.patch.object(hardwared.cloudlog, "event")

    for no_uploads, only_while_driving, located in ((False, False, True), (True, False, False), (True, True, True)):
      params.put_bool("DisableOnroadUploads", only_while_driving, block=True)
      params.put_bool("NoUploads", no_uploads, block=True)

      self.start_drive()

      packet = [call.kwargs for call in event.call_args_list if call.args == ("STATUS_PACKET",)][-1]
      assert ("networkInfo" in packet["deviceState"]["deviceState"]) == located, (no_uploads, only_while_driving)
      assert (packet["location"] is not None) == located, (no_uploads, only_while_driving)

  def test_refused_device(self, mocker):
    Params().put("DongleId", UNREGISTERED_DONGLE_ID, block=True)

    # comma's own version doesn't let such a device drive, and doesn't check that on a PC
    mocker.patch.object(hardwared, "PC", False, create=True)

    self.start_drive()
