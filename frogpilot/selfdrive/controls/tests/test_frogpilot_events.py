import pytest

import cereal.messaging as messaging

from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car.gm.values import CAR
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.car.psa.interface import CarInterface as PSAInterface
from openpilot.selfdrive.car.psa.values import CAR as PSA
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.controls.lib.drive_helpers import V_CRUISE_UNSET

from openpilot.frogpilot.selfdrive.car.frogpilot_car_events import FrogPilotCarEvents
from openpilot.frogpilot.selfdrive.car.tests.test_honda_pedal import honda_params
from openpilot.opgm.selfdrive.car.tests.test_gm import GMCar

EventName = car.CarEvent.EventName


class TestFrogPilotEvents:
  @pytest.fixture(autouse=True)
  def setup_controls(self, mocker):
    self.mocker = mocker

    self.pm = messaging.PubMaster(["carState"])

    self.start(GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True).CI)
    self.controls.startup_event = None

  def drive(self, frames, a_target=0., bookmark=False, brake_hold=False, button_enable=False, can_valid=True, cruise=False, distracted=False,
            faulted=False, parking_brake=False, pedal_lost=False, processes=(), resume=False):
    # What keeps comma's own events quiet
    calibration = messaging.new_message("liveCalibration")
    calibration.liveCalibration.calStatus = "calibrated"

    device_state = messaging.new_message("deviceState")
    device_state.deviceState.freeSpacePercent = 100

    driver_monitoring = messaging.new_message("driverMonitoringState")

    if distracted:
      driver_monitoring.driverMonitoringState.events = [car.CarEvent(name=EventName.preDriverDistracted, permanent=True)]

    frogpilot_car_state = messaging.new_message("frogpilotCarState")
    frogpilot_car_state.frogpilotCarState.pedalFaulted = faulted
    frogpilot_car_state.frogpilotCarState.pedalLost = pedal_lost

    location = messaging.new_message("liveLocationKalman")
    location.liveLocationKalman.deviceStable = True
    location.liveLocationKalman.inputsOK = True
    location.liveLocationKalman.posenetOK = True

    manager_state = messaging.new_message("managerState")
    manager_state.managerState.processes = list(processes)

    panda_states = messaging.new_message("pandaStates", 1, valid=True)
    panda_states.pandaStates[0].controlsAllowed = True
    panda_states.pandaStates[0].safetyModel = "gm"

    parameters = messaging.new_message("liveParameters")
    parameters.liveParameters.valid = True

    longitudinal_plan = messaging.new_message("longitudinalPlan")
    longitudinal_plan.longitudinalPlan.aTarget = a_target

    messages = [calibration, device_state, driver_monitoring, frogpilot_car_state, location, longitudinal_plan, manager_state, panda_states, parameters]

    if bookmark:
      messages.append(messaging.new_message("userFlag"))

    self.messages = [message.as_reader() for message in messages]

    for _ in range(frames):
      car_state = messaging.new_message("carState")
      car_state.carState.brakeHoldActive = brake_hold
      car_state.carState.buttonEvents = [{"type": "resumeCruise"}] * resume
      car_state.carState.canValid = can_valid
      car_state.carState.cruiseState.available = True
      car_state.carState.cruiseState.enabled = cruise
      car_state.carState.gearShifter = "low"
      car_state.carState.vEgo = 20.

      if button_enable:
        car_state.carState.events = [car.CarEvent(name=EventName.buttonEnable)]

      if parking_brake:
        car_state.carState.events = [car.CarEvent(name=EventName.parkBrake)]

      self.pm.send("carState", car_state)

      self.controls.step()

    message = messaging.recv_one(self.state_sock)
    assert message is not None

    return message.controlsState

  def start(self, CI):
    self.controls = Controls(CI=CI)
    self.controls.initialized = True

    sm = self.controls.sm
    sm.ignore_alive = list(sm.data)
    sm.ignore_valid = list(sm.data)
    self.mocker.patch.object(sm, "update", side_effect=lambda timeout: sm.update_msgs(0., self.messages))

    # A new publisher drops the subscribers it finds, so these come after controlsd's
    self.log_sock = messaging.sub_sock("frogpilotOnroadEvents", timeout=1000)
    self.state_sock = messaging.sub_sock("controlsState", conflate=True, timeout=1000)

  def test_bookmark(self):
    for paused, alert_type in ((False, "userBookmarkNotPaired/permanent"), (True, "bookmarkNotSaved/permanent")):
      Params().put_bool("NoLogging", paused)

      assert self.drive(1, bookmark=True).alertType == alert_type, paused

  def test_brake_hold(self):
    self.controls.frogpilot_car_events = FrogPilotCarEvents(honda_params(HONDA.HONDA_CIVIC, pedal=True))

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

    self.controls.v_cruise_helper.v_cruise_kph = V_CRUISE_UNSET

    # Resume without a set speed is refused too
    state = self.drive(1, button_enable=True, resume=True, **crashed)
    assert (state.alertType, state.enabled) == ("openpilotCrashed/noEntry", False)

  def test_cruise_still_on(self):
    self.controls.frogpilot_car_events = FrogPilotCarEvents(PSAInterface.get_non_essential_params(PSA.PSA_PEUGEOT_508))

    self.drive(1, button_enable=True, cruise=True, distracted=True)
    self.drive(1, cruise=True, distracted=True, parking_brake=True)

    # Driver monitoring's alert stays over it
    assert self.drive(25, cruise=True, distracted=True).alertType == "preDriverDistracted/permanent"

    self.drive(1, button_enable=True, cruise=True)
    self.drive(1, cruise=True, parking_brake=True)

    # It chimes once, after openpilot's own turn-off sound
    for frames, alert_type, sound in ((10, "parkBrake/userDisable", "disengage"), (30, "cruiseStillOn/permanent", "prompt"),
                                      (20, "cruiseStillOn/permanent", "none")):
      state = self.drive(frames, cruise=True)

      assert (state.alertType, state.alertSound) == (alert_type, sound)

  def test_dashcam_cruise_on(self):
    for case, candidate, is_release, alerts in (("ACC", CAR.CHEVROLET_MALIBU, True, [False, False, False, False]),
                                                ("openpilot switched off", CAR.CHEVROLET_EQUINOX_CC, False, [False, False, False, False]),
                                                ("record-only", CAR.CHEVROLET_MALIBU_CC, True, [True, False, False, True])):
      Params().put_bool("IsReleaseBranch", is_release)

      CI = GMCar(candidate).CI
      CI.CP.passive = True

      self.start(CI)
      self.controls.initialized = False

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

  def test_regen(self):
    self.drive(1, button_enable=True)

    assert self.drive(49, a_target=-2.).alertType == ""
    assert self.drive(1, a_target=-2.).alertType == "regenLimited/warning"

    # It stays over the fault's alert
    assert self.drive(110, a_target=-2., faulted=True).alertType == "regenLimited/warning"

  def test_steering_only(self):
    for case, candidate, passive, alerts in (("ACC", CAR.CHEVROLET_BOLT_EUV, False, [False, False, False]),
                                             ("openpilot switched off", CAR.CHEVROLET_EQUINOX_CC, True, [False, False, False]),
                                             ("steering-only", CAR.CHEVROLET_EQUINOX_CC, False, [False, True, False])):
      CI = GMCar(candidate).CI
      CI.CP.passive = passive

      self.start(CI)

      # comma's start message has the first 5 seconds
      states = [self.drive(frames) for frames in (490, 20, 500)]

      assert states[0].alertType.startswith("startup"), case
      assert [state.alertType == "steeringOnly/permanent" for state in states] == alerts, case
