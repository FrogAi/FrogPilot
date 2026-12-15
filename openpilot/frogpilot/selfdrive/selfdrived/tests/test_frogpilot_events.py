import openpilot.cereal.messaging as messaging

from unittest import mock

from opendbc.car.gm.values import CAR
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.psa.interface import CarInterface as PSAInterface
from opendbc.car.psa.values import CAR as PSA
from openpilot.cereal import log
from openpilot.common.hardware import HARDWARE
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

from openpilot.frogpilot.selfdrive.car.frogpilot_car_events import FrogPilotCarEvents
from openpilot.frogpilot.selfdrive.car.tests.test_honda_pedal import honda_params
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params

# What keeps comma's own events quiet
READY_MESSAGES = {
  "deviceMotion": {"inputsOK": True, "posenetOK": True},
  "deviceState": {"freeSpacePercent": 100.},
  "extrinsicsCalibration": {"calStatus": "calibrated", "rpyCalib": [0., 0., 0.]},
  "pandaStates": [{"controlsAllowed": True, "safetyModel": "gm"}],
  "vehicleParameters": {"valid": True},
}


class TestFrogPilotEvents(OpenpilotTestCase):
  def setup_method(self):
    self.pm = messaging.PubMaster(["carState"])

    self.start(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True))
    self.selfdrived.startup_event = None

  def drive(self, frames, a_target=0., bookmark=False, brake_hold=False, button_enable=False, can_valid=True, cruise=False, distraction="none", faulted=False,
            parking_brake=False, pedal_lost=False, processes=(), radar_can_error=False, resume=False):
    fields = {
      **{service: {} for service in self.services},
      **READY_MESSAGES,
      "carControl": {"longActive": True},
      "driverMonitoringState": {"activePolicy": "vision", "alertLevel": distraction},
      "frogpilotCarState": {"pedalFaulted": faulted, "pedalLost": pedal_lost},
      "longitudinalPlan": {"aTarget": a_target},
      "managerState": {"processes": list(processes)},
      "radarState": {"radarErrors": {"canError": radar_can_error}},
    }

    if bookmark:
      fields["userBookmark"] = {}

    self.messages = [log.Event.new_message(valid=True, **{service: values}).as_reader() for service, values in fields.items()]

    car_state = {
      "brakeHoldActive": brake_hold,
      "buttonEnable": button_enable,
      "buttonEvents": [{"type": "resumeCruise"}] * resume,
      "canValid": can_valid,
      "cruiseState": {"available": True, "enabled": cruise},
      "gearShifter": "low",
      "parkingBrake": parking_brake,
      "vCruise": 255.,
      "vEgo": 20.,
    }

    for _ in range(frames):
      self.pm.send("carState", messaging.new_message(None, carState=car_state))

      self.selfdrived.step()

    message = messaging.recv_one(self.state_sock)
    assert message is not None

    return message.selfdriveState

  def start(self, CP):
    self.selfdrived = SelfdriveD(CP)
    self.selfdrived.initialized = True

    sm = self.selfdrived.sm
    sm.simulation = True
    sm.update = mock.Mock(side_effect=lambda timeout: sm.update_msgs(0., self.messages))

    self.services = sm.static_freq_services - set(sm.ignore_alive)

    # A new publisher drops the subscribers it finds, so these come after selfdrived's
    self.log_sock = messaging.sub_sock("frogpilotOnroadEvents", timeout=1000)
    self.state_sock = messaging.sub_sock("selfdriveState", conflate=True, timeout=1000)

  def test_bookmark(self):
    for paused, alert_type in ((False, "userBookmarkNotPaired/permanent"), (True, "bookmarkNotSaved/permanent")):
      self.selfdrived.params.put_bool("NoLogging", paused, block=True)

      assert self.drive(1, bookmark=True).alertType == alert_type, paused

  def test_brake_hold(self):
    self.selfdrived.frogpilot_car_events = FrogPilotCarEvents(honda_params(HONDA.HONDA_CIVIC, pedal=True))

    state = self.drive(1, brake_hold=True, button_enable=True)

    assert (state.alertType, state.enabled) == ("pedalBrakeHold/noEntry", False)

    assert self.drive(1, button_enable=True).enabled

    state = self.drive(1, brake_hold=True)

    assert (state.alertType, state.enabled) == ("pedalBrakeHold/userDisable", False)

  def test_crash(self):
    crashed = {"processes": [{"exitCode": 1, "name": "radard", "shouldBeRunning": True}]}
    stopped = {"processes": [{"name": "radard", "shouldBeRunning": True}]}

    self.drive(1, button_enable=True)

    assert self.drive(1, **stopped).alertType == "processNotRunning/softDisable"
    assert self.drive(1, **crashed).alertType == "openpilotCrashed/softDisable"

    state = self.drive(500, **crashed)
    assert (state.alertType, state.enabled) == ("openpilotCrashed/permanent", False)

    # Resume without a set speed is refused too
    state = self.drive(1, button_enable=True, resume=True, **crashed)
    assert (state.alertType, state.enabled) == ("openpilotCrashed/noEntry", False)

  def test_cruise_still_on(self):
    self.selfdrived.frogpilot_car_events = FrogPilotCarEvents(PSAInterface.get_non_essential_params(PSA.PSA_PEUGEOT_508))

    self.drive(1, button_enable=True, cruise=True, distraction="one")
    self.drive(1, cruise=True, distraction="one", parking_brake=True)

    # Driver monitoring's alert stays over it
    assert self.drive(25, cruise=True, distraction="one").alertType == "driverDistracted1/permanent"

    self.drive(1, button_enable=True, cruise=True)
    self.drive(1, cruise=True, parking_brake=True)

    # It chimes once, after openpilot's own turn-off sound
    for frames, alert_type, sound in ((10, "parkBrake/userDisable", "disengage"), (30, "cruiseStillOn/permanent", "prompt"),
                                      (20, "cruiseStillOn/permanent", "none")):
      state = self.drive(frames, cruise=True)

      assert (state.alertType, state.alertSound) == (alert_type, sound)

  def test_dashcam_cruise_on(self):
    for case, CP, alerts in (("ACC", gm_params(CAR.CHEVROLET_MALIBU, is_release=True), [False, False, False, False]),
                             ("openpilot switched off", gm_params(CAR.CHEVROLET_EQUINOX_CC), [False, False, False, False]),
                             ("record-only", gm_params(CAR.CHEVROLET_MALIBU_CC, is_release=True), [True, False, False, True])):
      CP.passive = True

      self.start(CP)
      self.selfdrived.initialized = False

      # Cruise comes on while openpilot is still starting. The alert lasts 3 seconds, and comes back each time cruise comes on
      states = [self.drive(frames, can_valid=can_valid, cruise=cruise) for frames, can_valid, cruise in
                ((1, False, True), (310, True, True), (1, True, False), (1, True, True))]

      assert [state.alertType == "dashcamCruiseOn/permanent" for state in states] == alerts, case

  def test_fault(self):
    self.drive(100, faulted=True)
    state = self.drive(1, button_enable=True, faulted=True)

    assert (state.alertType, state.enabled, state.engageable) == ("pedalFault/noEntry", False, False)

    assert self.drive(1, button_enable=True).enabled

    assert self.drive(100, faulted=True).alertType == "pedalFault/softDisable"
    assert not self.drive(300, faulted=True).enabled

  def test_log(self):
    self.drive(101, faulted=True)

    logged = []
    for message in messaging.drain_sock(self.log_sock):
      logged.append([(str(event.name), event.noEntry, event.softDisable) for event in message.frogpilotOnroadEvents.events])

    # At the start, as the fault comes, and a second after the start
    assert logged == [[], [("pedalFault", True, True)], [("pedalFault", True, True)]]

  def test_pedal_lost(self):
    for pedal_lost, alert_type in ((False, "canError/immediateDisable"), (True, "pedalLost/immediateDisable")):
      self.drive(1, button_enable=True)

      state = self.drive(1, can_valid=False, pedal_lost=pedal_lost)

      assert (state.alertType, state.enabled, state.engageable) == (alert_type, False, False)

    assert self.drive(401, can_valid=False, pedal_lost=True).alertType == "pedalLost/permanent"

  def test_pedal_lost_with_radar(self):
    self.drive(1, button_enable=True)

    assert self.drive(1, can_valid=False, pedal_lost=True, radar_can_error=True).alertType == "canError/immediateDisable"

  def test_regen(self):
    self.drive(1, button_enable=True)

    assert self.drive(49, a_target=-2.).alertType == ""
    assert self.drive(1, a_target=-2.).alertType == "regenLimited/warning"

    # It stays over the fault's alert
    assert self.drive(110, a_target=-2., faulted=True).alertType == "regenLimited/warning"

  def test_steering_only(self, mocker):
    device_type = mocker.patch.object(HARDWARE, "get_device_type")

    for case, device, candidate, passive, alerts in (("ACC", "tizi", CAR.CHEVROLET_BOLT_EUV, False, [False, False, False]),
                                                     ("openpilot switched off", "tizi", CAR.CHEVROLET_EQUINOX_CC, True, [False, False, False]),
                                                     ("steering-only", "tizi", CAR.CHEVROLET_EQUINOX_CC, False, [False, True, False]),
                                                     ("steering-only, comma four", "mici", CAR.CHEVROLET_EQUINOX_CC, False, [True, False, False])):
      device_type.return_value = device

      CP = gm_params(candidate)
      CP.passive = passive

      self.start(CP)

      # comma's start message has the first 5 seconds, except on the comma four, which doesn't show it
      states = [self.drive(frames) for frames in (490, 20, 500)]

      assert states[0].alertType.startswith("startup") == (device != "mici"), case
      assert [state.alertType == "steeringOnly/permanent" for state in states] == alerts, case
