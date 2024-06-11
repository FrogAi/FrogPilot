import pytest

from cereal import car, log
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.gm.values import CAR as GM
from openpilot.selfdrive.controls.controlsd import Controls, SOFT_DISABLE_TIME
from openpilot.selfdrive.controls.lib.events import Events, ET, Alert, Priority, AlertSize, AlertStatus, VisualAlert, \
                                          AudibleAlert, EVENTS
from openpilot.selfdrive.car.mock.values import CAR as MOCK

EventName = car.CarEvent.EventName
State = log.ControlsState.OpenpilotState

# The event types that maintain the current state
MAINTAIN_STATES = {State.enabled: (None,), State.disabled: (None,), State.softDisabling: (ET.SOFT_DISABLE,),
                   State.preEnabled: (ET.PRE_ENABLE,), State.overriding: (ET.OVERRIDE_LATERAL, ET.OVERRIDE_LONGITUDINAL)}
ALL_STATES = tuple(State.schema.enumerants.values())
# The event types checked in DISABLED section of state machine
ENABLE_EVENT_TYPES = (ET.ENABLE, ET.PRE_ENABLE, ET.OVERRIDE_LATERAL, ET.OVERRIDE_LONGITUDINAL)


def make_event(event_types):
  event = {}
  for ev in event_types:
    event[ev] = Alert("", "", AlertStatus.normal, AlertSize.small, Priority.LOW,
                      VisualAlert.none, AudibleAlert.none, 1.)
  EVENTS[0] = event
  return 0


class TestStateMachine:

  @pytest.fixture(autouse=True)
  def restore_events(self, mocker):
    mocker.patch.dict(EVENTS)

  def setup_method(self):
    CarInterface, CarController, CarState = interfaces[MOCK.MOCK]
    CP = CarInterface.get_non_essential_params(MOCK.MOCK)
    CI = CarInterface(CP, CarController, CarState)

    self.controlsd = Controls(CI=CI)
    self.controlsd.events = Events()
    self.controlsd.soft_disable_timer = int(SOFT_DISABLE_TIME / DT_CTRL)
    self.CS = car.CarState()

  def set_healthy(self):
    self.controlsd.initialized = True
    self.controlsd.startup_event = None
    self.CS.canValid = True

    sm = self.controlsd.sm
    sm.alive = dict.fromkeys(sm.data, True)
    sm.freq_ok = dict.fromkeys(sm.data, True)

    sm.data["deviceState"] = log.DeviceState.new_message(freeSpacePercent=100).as_reader()
    sm.data["liveCalibration"] = log.LiveCalibrationData.new_message(calStatus="calibrated").as_reader()

  def test_immediate_disable(self):
    for state in ALL_STATES:
      for et in MAINTAIN_STATES[state]:
        self.controlsd.events.add(make_event([et, ET.IMMEDIATE_DISABLE]))
        self.controlsd.state = state
        self.controlsd.state_transition(self.CS)
        assert State.disabled == self.controlsd.state
        self.controlsd.events.clear()

  def test_immediate_disable_with_user_disable(self):
    self.controlsd.events.add(make_event([ET.IMMEDIATE_DISABLE, ET.USER_DISABLE]))
    self.controlsd.state = State.enabled
    self.controlsd.state_transition(self.CS)
    assert ET.IMMEDIATE_DISABLE in self.controlsd.current_alert_types

  def test_bookmark(self):
    self.set_healthy()
    self.controlsd.CP.passive = True
    self.controlsd.sm.updated["userFlag"] = True

    # A new device has no prime type yet
    for prime_type, event in ((None, EventName.userBookmarkNotPaired), ("-1", EventName.userBookmarkNotPaired), ("0", EventName.userFlag)):
      if prime_type is not None:
        self.controlsd.params.put("PrimeType", prime_type)
      self.controlsd.update_events(self.CS)

      assert self.controlsd.events.names == [event], prime_type

  def test_brake_hold(self):
    self.controlsd.events.add(EventName.brakeHold)
    self.controlsd.events.add(EventName.buttonEnable)

    # Turns on from brake hold, and stays on
    for _ in range(2):
      self.controlsd.state_transition(self.CS)
      assert self.controlsd.state == State.enabled

  def test_fault_name(self):
    sm = self.controlsd.sm
    sm.recv_frame["managerState"] = 1

    cases = (
      ("alive", "liveParameters", "paramsd", EventName.processNotRunning),
      ("alive", "modelV2", None, EventName.commIssue),
      ("alive", "radarState", None, EventName.radarFault),
      ("alive", "radarState", "radard", EventName.processNotRunning),
      ("freq_ok", "modelV2", None, EventName.commIssueAvgFreq),
    )

    for check, service, stopped, event in cases:
      self.set_healthy()
      getattr(sm, check)[service] = False

      # radard's messages are invalid whenever the model's are late
      sm.valid["radarState"] = service != "modelV2"

      processes = [{"name": name, "running": name != stopped, "shouldBeRunning": True} for name in ("paramsd", "radard")]
      sm.data["managerState"] = log.ManagerState.new_message(processes=processes).as_reader()

      self.controlsd.update_events(self.CS)

      assert self.controlsd.events.names == [event], (check, service, stopped)

  def test_radar_errors(self):
    self.set_healthy()

    cases = (
      ("canError", False, [EventName.radarFault]),
      ("fault", False, []),
      ("fault", True, [EventName.radarFault]),
      ("radarUnavailableTemporary", False, []),
      ("radarUnavailableTemporary", True, [EventName.radarTempUnavailable]),
    )

    for error, openpilot_long, events in cases:
      self.controlsd.CP.openpilotLongitudinalControl = openpilot_long
      self.controlsd.sm.data["radarState"] = log.RadarState.new_message(radarErrors=[error]).as_reader()
      self.controlsd.update_events(self.CS)

      assert self.controlsd.events.names == events, (error, openpilot_long)

  def test_startup_cruise(self):
    self.set_healthy()

    cases = (
      (GM.CHEVROLET_BOLT_CC, True, [], False),
      (MOCK.MOCK, False, [], False),
      (MOCK.MOCK, True, [], True),
      (MOCK.MOCK, True, [EventName.pcmEnable], False),
    )

    for fingerprint, cruise_on, events, shown in cases:
      self.controlsd.CP.carFingerprint = fingerprint
      self.controlsd.startup_cruise_checked = False

      self.CS.cruiseState.enabled = cruise_on
      self.CS.events = [car.CarEvent(name=event) for event in events]
      self.controlsd.update_events(self.CS)

      assert (EventName.startupCruiseCanceled in self.controlsd.events.names) == shown, (fingerprint, cruise_on, events)

      # Cruise that comes on later is the driver's own doing
      self.CS.cruiseState.enabled = True
      self.CS.events = []
      self.controlsd.update_events(self.CS)

      assert EventName.startupCruiseCanceled not in self.controlsd.events.names, (fingerprint, cruise_on, events)

  def test_ldw_switch(self, mocker):
    one_pass = mocker.Mock()
    one_pass.is_set.side_effect = [False, True]

    self.controlsd.params.put_bool("IsLdwEnabled", True)
    self.controlsd.params_thread(one_pass)

    assert self.controlsd.is_ldw_enabled

  def test_learner_waits_for_calibration(self):
    self.controlsd.initialized = True
    self.controlsd.sm.seen["liveParameters"] = True

    for status, shown in (("uncalibrated", False), ("calibrated", True)):
      self.controlsd.sm.data["liveCalibration"] = log.LiveCalibrationData.new_message(calStatus=status).as_reader()
      self.controlsd.update_events(self.CS)

      assert (EventName.paramsdTemporaryError in self.controlsd.events.names) == shown, status

  def test_user_disable(self):
    for state in ALL_STATES:
      for et in MAINTAIN_STATES[state]:
        self.controlsd.events.add(make_event([et, ET.USER_DISABLE]))
        self.controlsd.state = state
        self.controlsd.state_transition(self.CS)
        assert State.disabled == self.controlsd.state
        self.controlsd.events.clear()

  def test_soft_disable(self):
    for state in ALL_STATES:
      if state == State.preEnabled:  # preEnabled considers NO_ENTRY instead
        continue
      for et in MAINTAIN_STATES[state]:
        self.controlsd.events.add(make_event([et, ET.SOFT_DISABLE]))
        self.controlsd.state = state
        self.controlsd.state_transition(self.CS)
        assert self.controlsd.state == State.disabled if state == State.disabled else State.softDisabling
        self.controlsd.events.clear()

  def test_soft_disable_timer(self):
    self.controlsd.state = State.enabled
    self.controlsd.events.add(make_event([ET.SOFT_DISABLE]))
    self.controlsd.state_transition(self.CS)
    for _ in range(int(SOFT_DISABLE_TIME / DT_CTRL)):
      assert self.controlsd.state == State.softDisabling
      self.controlsd.state_transition(self.CS)

    assert self.controlsd.state == State.disabled

  def test_no_entry(self):
    # Make sure noEntry keeps us disabled
    for et in ENABLE_EVENT_TYPES:
      self.controlsd.events.add(make_event([ET.NO_ENTRY, et]))
      self.controlsd.state_transition(self.CS)
      assert self.controlsd.state == State.disabled
      self.controlsd.events.clear()

  def test_no_entry_pre_enable(self):
    # preEnabled with noEntry event
    self.controlsd.state = State.preEnabled
    self.controlsd.events.add(make_event([ET.NO_ENTRY, ET.PRE_ENABLE]))
    self.controlsd.state_transition(self.CS)
    assert self.controlsd.state == State.preEnabled

  def test_maintain_states(self):
    # Given current state's event type, we should maintain state
    for state in ALL_STATES:
      for et in MAINTAIN_STATES[state]:
        self.controlsd.state = state
        self.controlsd.events.add(make_event([et]))
        self.controlsd.state_transition(self.CS)
        assert self.controlsd.state == state
        self.controlsd.events.clear()
