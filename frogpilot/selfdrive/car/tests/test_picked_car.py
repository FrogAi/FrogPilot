import json

import cereal.messaging as messaging

from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car import car_helpers, gen_empty_fingerprint
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.honda.values import CAR
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.car.vin import VIN_UNKNOWN

FingerprintSource = car.CarParams.FingerprintSource


class TestPickedCar:
  def start(self, mocker, picked, recognized, source):
    params = Params()
    params.put_bool("OpenpilotEnabledToggle", True)
    params.remove("PickedCar")

    if picked is not None:
      params.put("PickedCar", json.dumps({"name": "Picked Car", "platform": picked}))

    mocker.patch.object(car_helpers, "fingerprint", return_value=(recognized, gen_empty_fingerprint(), VIN_UNKNOWN, [], source, True))
    mocker.patch.object(messaging, "recv_one_retry", side_effect=[messaging.new_message("can", 1), messaging.new_message("pandaStates", 1)])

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
        mocker.patch.object(card.CI, "can_parsers", [mocker.Mock(bus_timeout=False, can_valid=can_valid, invalid_messages=set())])

        events = messaging.new_message("onroadEvents", int(initializing))

        if initializing:
          events.onroadEvents[0].name = "controlsInitializing"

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
