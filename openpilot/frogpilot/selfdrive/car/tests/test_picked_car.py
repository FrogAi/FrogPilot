import openpilot.cereal.messaging as messaging

from opendbc.can import CANParser
from opendbc.car import car_helpers, gen_empty_fingerprint, structs
from opendbc.car.honda.values import CAR
from opendbc.car.toyota.values import CAR as TOYOTA
from opendbc.car.vin import VIN_UNKNOWN
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car

FingerprintSource = structs.CarParams.FingerprintSource


class TestPickedCar(OpenpilotTestCase):
  def start(self, mocker, picked, recognized, source):
    params = Params()
    params.put_bool("OpenpilotEnabledToggle", True, block=True)
    params.remove("PickedCar")

    if picked is not None:
      params.put("PickedCar", {"name": "Picked Car", "platform": picked}, block=True)

    mocker.patch.object(car_helpers, "fingerprint", return_value=(recognized, gen_empty_fingerprint(), VIN_UNKNOWN, [], source, True))
    mocker.patch.object(messaging, "recv_one_retry", return_value=messaging.new_message("can", 1))

    return Car()

  def test_controls_start(self, mocker):
    pm = messaging.PubMaster(["carControl", "onroadEvents"])

    for case, picked, recognized, source, steps in (
      ("named by FINGERPRINT, bad messages", None, CAR.HONDA_CIVIC, FingerprintSource.fixed, ((False, False, True),)),
      ("picked, good messages early", CAR.HONDA_CIVIC, None, FingerprintSource.can, ((True, True, False), (False, False, True))),
      ("picked, good messages late", CAR.HONDA_CIVIC, None, FingerprintSource.can, ((False, False, False), (False, True, True), (False, False, True))),
      ("recognized, bad messages", CAR.HONDA_CIVIC, CAR.HONDA_CIVIC, FingerprintSource.fw, ((True, False, False), (False, False, True))),
    ):
      Params().remove("ControlsReady")

      card = self.start(mocker, picked, recognized, source)

      init = mocker.patch.object(card.CI, "init")

      sendcan = messaging.sub_sock("sendcan")

      for step, (initializing, can_valid, started) in enumerate(steps):
        mocker.patch.object(CANParser, "can_valid", can_valid)

        events = messaging.new_message("onroadEvents", int(initializing))

        if initializing:
          events.onroadEvents[0].name = "selfdriveInitializing"

        pm.send("carControl", messaging.new_message("carControl"))
        pm.send("onroadEvents", events)

        card.step()

        assert init.call_count == started, (case, step)
        assert Params().get_bool("ControlsReady", block=started) == started, (case, step)
        assert bool(messaging.drain_sock(sendcan)) == started, (case, step)

  def test_platform(self, mocker):
    for picked, recognized, source, platform, final_source in (
      (CAR.HONDA_CIVIC, None, FingerprintSource.can, CAR.HONDA_CIVIC, "fixed"),
      (CAR.HONDA_CIVIC, TOYOTA.TOYOTA_COROLLA_TSS2, FingerprintSource.fw, TOYOTA.TOYOTA_COROLLA_TSS2, "fw"),
      ("REMOVED_CAR", None, FingerprintSource.can, "MOCK", "can"),
    ):
      CP = self.start(mocker, picked, recognized, source).CP

      assert (CP.carFingerprint, CP.fingerprintSource) == (platform, final_source), (picked, recognized)
