import cereal.messaging as messaging

from parameterized import parameterized

from cereal import car, log
from openpilot.common.conversions import Conversions as CV
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.gm.values import CAR as GM, AccState, CruiseButtons, GMFlags
from openpilot.selfdrive.car.hyundai.values import CAR as HYUNDAI
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.controls.lib.drive_helpers import V_CRUISE_INITIAL, VCruiseHelper
from openpilot.selfdrive.controls.lib.events import ET, Events

from openpilot.opgm.selfdrive.car.tests.test_gm import GMCar, cc_long_car, gm_params

ButtonEvent = car.CarState.ButtonEvent
ButtonType = car.CarState.ButtonEvent.Type
EventName = car.CarEvent.EventName
State = log.ControlsState.OpenpilotState

ACCEL_PRESS = (ButtonType.accelCruise, True)
CANCEL_PRESS = (ButtonType.cancel, True)
DECEL_PRESS = (ButtonType.decelCruise, True)
DECEL_RELEASE = (ButtonType.decelCruise, False)

ENGAGE_SPEED_KPH = 72.
LAST_SET_SPEED_KPH = 108.


# GM's flags mean something else on other brands
def hyundai_params():
  return car.CarParams(carFingerprint=HYUNDAI.HYUNDAI_SONATA, carName="hyundai", flags=GMFlags.CC_LONG.value, pcmCruise=True, safetyConfigs=[{}])


class TestGMCarEvents:
  def event_names(self, gm_car):
    return [event.name for event in gm_car.read().events]

  # With no slowing asked for, the driver turned cruise off
  @parameterized.expand([(24.9, -1., True), (25.1, -1., False), (24.9, 0., False)])
  def test_cruise_canceled(self, speed, accel, raised):
    gm_car = cc_long_car()
    gm_car.set_cruise(speed, 24.)
    gm_car.run(1, accel=accel, enabled=True, long_active=True)

    gm_car.set_signals("ECMEngineStatus", CruiseActive=0)

    assert (EventName.speedTooLow in self.event_names(gm_car)) == raised

  @parameterized.expand([
    (True, "EBCMRegenPaddle", {"RegenPaddle": 0}, False),
    (True, "EBCMRegenPaddle", {"RegenPaddle": 1}, True),
    (True, "AEBCmd", {"AEBCmdActive": 1}, True),
    (False, "EBCMRegenPaddle", {"RegenPaddle": 1}, False),
  ])
  def test_pedal_let_go(self, pedal, message, signals, lets_go):
    gm_car = GMCar(GM.CHEVROLET_BOLT_CC, experimental_long=True, pedal=pedal)
    gm_car.set_signals(message, **signals)

    assert (EventName.gasPressedOverride in self.event_names(gm_car)) == lets_go

  @parameterized.expand([
    (GM.CHEVROLET_BOLT_CC, True, float("inf")),
    (GM.CHEVROLET_BOLT_EUV, False, 1),
    (GM.CHEVROLET_BOLT_EUV, True, 101),
  ])
  def test_resume_required(self, candidate, pedal, first_frame):
    gm_car = GMCar(candidate, experimental_long=True, pedal=pedal)
    gm_car.control(long_active=True, resume=True)

    # The count starts over at each stop
    for stop in range(2):
      gm_car.set_signals("AcceleratorPedal2", CruiseState=AccState.STANDSTILL)

      for frame in range(1, 103):
        assert (EventName.resumeRequired in self.event_names(gm_car)) == (frame >= first_frame), (stop, frame)

      gm_car.set_signals("AcceleratorPedal2", CruiseState=AccState.ACTIVE)

      assert EventName.resumeRequired not in self.event_names(gm_car), stop

  @parameterized.expand([(True, 21.9, True, True), (True, 22.1, True, False), (True, 21.9, False, False), (False, 21.9, True, False)])
  def test_speed_too_low(self, experimental_long, speed, cruise_enabled, raised):
    gm_car = GMCar(GM.CHEVROLET_BOLT_CC, experimental_long)
    gm_car.set_cruise(speed, 24.)
    gm_car.set_signals("ECMEngineStatus", CruiseActive=cruise_enabled)

    assert (EventName.speedTooLow in self.event_names(gm_car)) == raised


class TestGMCruiseOff:
  def test_alert_text(self):
    events = Events()
    events.add(EventName.wrongCarMode)

    (alert,) = events.create_alerts([ET.NO_ENTRY], [gm_params(GM.CHEVROLET_BOLT_CC), car.CarState(), None, False, 0, None])

    assert alert.alert_text_2 == "Press Cruise On/Off, Then Press SET"


class TestGMForcedSlowDown:
  def accel(self, CP, speed, awareness=1., state=State.enabled):
    CarInterfaceClass, CarController, CarState = interfaces[CP.carFingerprint]

    controls = Controls(CI=CarInterfaceClass(CP, CarController, CarState))
    controls.enabled = True
    controls.events = Events()
    controls.state = state

    driver_monitoring = messaging.new_message("driverMonitoringState")
    driver_monitoring.driverMonitoringState.awarenessStatus = awareness

    plan = messaging.new_message("longitudinalPlan")
    plan.longitudinalPlan.aTarget = -3.

    controls.sm.update_msgs(0., [driver_monitoring.as_reader(), plan.as_reader()])

    CS = car.CarState(vEgo=speed * CV.MPH_TO_MS).as_reader()
    for _ in range(2):
      CC, _ = controls.state_control(CS)

    return CC.actuators.accel

  @parameterized.expand([
    ({"awareness": -0.1}, 25., []),
    ({"awareness": -0.1}, 26., [CruiseButtons.DECEL_SET]),
    ({"state": State.softDisabling}, 25., []),
  ])
  def test_button_presses(self, hold, speed, presses):
    gm_car = cc_long_car()
    gm_car.set_cruise(speed, speed)

    assert [button for _, button in gm_car.press(1, self.accel(gm_car.CP, speed, **hold))] == presses

  @parameterized.expand([(GM.CHEVROLET_BOLT_CC, 1.), (GM.CHEVROLET_BOLT_EUV, -0.1)])
  def test_no_hold(self, candidate, awareness):
    assert self.accel(gm_params(candidate, experimental_long=True), 30., awareness) < -2.


class TestVCruiseHelperCCLong:
  def setup_method(self):
    self.v_cruise_helper = VCruiseHelper(gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True))

  def engage_after(self, events):
    for button, pressed in events:
      CS = car.CarState(cruiseState={"available": True})
      CS.buttonEvents = [ButtonEvent(pressed=pressed, type=button)]

      self.v_cruise_helper.update_v_cruise(CS, enabled=False, is_metric=False)

    self.v_cruise_helper.update_v_cruise(car.CarState(cruiseState={"available": True}), enabled=False, is_metric=False)
    self.v_cruise_helper.initialize_v_cruise(car.CarState(vEgo=ENGAGE_SPEED_KPH * CV.KPH_TO_MS), V_CRUISE_INITIAL)

    return self.v_cruise_helper.v_cruise_kph

  def set_last_speed(self):
    self.v_cruise_helper.initialize_v_cruise(car.CarState(vEgo=LAST_SET_SPEED_KPH * CV.KPH_TO_MS), V_CRUISE_INITIAL)
    self.v_cruise_helper.update_v_cruise(car.CarState(cruiseState={"available": True}), enabled=False, is_metric=False)

  # A button still held when cruise comes back on would keep changing the set speed
  def test_cruise_off(self):
    self.v_cruise_helper.button_timers[ButtonType.accelCruise] = 1
    self.v_cruise_helper.update_v_cruise(car.CarState(), enabled=True, is_metric=False)

    assert self.v_cruise_helper.button_timers[ButtonType.accelCruise] == 0

  @parameterized.expand([
    ((), ENGAGE_SPEED_KPH),
    ((ACCEL_PRESS,), LAST_SET_SPEED_KPH),
    ((ACCEL_PRESS, CANCEL_PRESS), LAST_SET_SPEED_KPH),
    ((ACCEL_PRESS, DECEL_PRESS), ENGAGE_SPEED_KPH),
    ((ACCEL_PRESS, DECEL_RELEASE), LAST_SET_SPEED_KPH),
  ])
  def test_engage(self, events, speed):
    self.set_last_speed()

    assert self.engage_after(events) == speed

  def test_engage_without_last_speed(self):
    self.set_last_speed()
    self.v_cruise_helper.update_v_cruise(car.CarState(cruiseState={"available": False}), enabled=False, is_metric=False)

    assert self.engage_after((ACCEL_PRESS,)) == ENGAGE_SPEED_KPH

  def test_floor(self):
    self.v_cruise_helper.initialize_v_cruise(car.CarState(), V_CRUISE_INITIAL)

    for pressed in (True, False):
      CS = car.CarState(cruiseState={"available": True})
      CS.buttonEvents = [ButtonEvent(pressed=pressed, type=ButtonType.decelCruise)]

      self.v_cruise_helper.update_v_cruise(CS, enabled=True, is_metric=True)

    assert self.v_cruise_helper.v_cruise_kph == V_CRUISE_INITIAL

  def test_pcm_speed(self):
    self.v_cruise_helper.initialize_v_cruise(car.CarState(vEgo=LAST_SET_SPEED_KPH * CV.KPH_TO_MS), V_CRUISE_INITIAL)

    CS = car.CarState(cruiseState={"available": True, "speed": 20., "speedCluster": 20.})
    self.v_cruise_helper.update_v_cruise(CS, enabled=True, is_metric=False)

    assert self.v_cruise_helper.v_cruise_kph == LAST_SET_SPEED_KPH


class TestVCruiseHelperOtherCars:
  def test_engage(self):
    helper = VCruiseHelper(car.CarParams(pcmCruise=False))
    helper.initialize_v_cruise(car.CarState(vEgo=LAST_SET_SPEED_KPH * CV.KPH_TO_MS), V_CRUISE_INITIAL)

    CS = car.CarState(cruiseState={"available": True})
    CS.buttonEvents = [ButtonEvent(pressed=True, type=ButtonType.accelCruise)]
    helper.update_v_cruise(CS, enabled=False, is_metric=False)

    CS = car.CarState(vEgo=ENGAGE_SPEED_KPH * CV.KPH_TO_MS)
    CS.buttonEvents = [ButtonEvent(pressed=False, type=ButtonType.setCruise)]
    helper.initialize_v_cruise(CS, V_CRUISE_INITIAL)

    assert helper.v_cruise_kph == ENGAGE_SPEED_KPH

  def test_pcm_speed(self):
    for CP in (gm_params(GM.CHEVROLET_BOLT_CC), hyundai_params()):
      helper = VCruiseHelper(CP)
      helper.update_v_cruise(car.CarState(cruiseState={"available": True, "speed": 25.}), enabled=False, is_metric=False)

      assert helper.v_cruise_kph == 90., CP.carFingerprint
