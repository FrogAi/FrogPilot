from opendbc.car import gen_empty_fingerprint
from opendbc.car.gm.interface import CarInterface
from opendbc.car.gm.values import CAR, CanBus, GMFlags
from opendbc.car.hyundai.values import CAR as HYUNDAI
from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.car_events import CarEvents
from openpilot.selfdrive.car.cruise import V_CRUISE_INITIAL, VCruiseHelper
from openpilot.selfdrive.selfdrived.events import ET

ButtonEvent = car.CarState.ButtonEvent
ButtonType = car.CarState.ButtonEvent.Type
EventName = log.OnroadEvent.EventName

ACCEL_PRESS = (ButtonType.accelCruise, True)
CANCEL_PRESS = (ButtonType.cancel, True)
DECEL_PRESS = (ButtonType.decelCruise, True)
DECEL_RELEASE = (ButtonType.decelCruise, False)

ENGAGE_SPEED_KPH = 72.
LAST_SET_SPEED_KPH = 108.

PEDAL_SENSOR_ADDRESS = 0x201


def gm_params(candidate, alpha_long=False, is_release=False, pedal=False):
  fingerprint = gen_empty_fingerprint()

  if pedal:
    # A pedal goes with the camera harness, whose camera sends a 4-byte 0x180 on bus 2
    fingerprint[CanBus.CAMERA][0x180] = 4
    fingerprint[CanBus.POWERTRAIN][PEDAL_SENSOR_ADDRESS] = 6

  return CarInterface.get_params(candidate, fingerprint, [], alpha_long, is_release, False)


# GM's flags mean something else on other brands
def hyundai_params():
  return car.CarParams(brand="hyundai", carFingerprint=HYUNDAI.HYUNDAI_SONATA, flags=GMFlags.CC_LONG.value, pcmCruise=True)


class TestGMCarEvents(OpenpilotTestCase):
  # With no slowing asked for, the driver turned cruise off
  @parameterized.expand([(24.9, -1., True), (25.1, -1., False), (24.9, 0., False)])
  def test_cruise_canceled(self, speed, accel, raised):
    CS = car.CarState(vEgo=speed * CV.MPH_TO_MS)
    CS_prev = car.CarState(cruiseState={"enabled": True})

    names = CarEvents(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True)).update(CS, CS_prev, car.CarControl(actuators={"accel": accel})).names

    assert (EventName.speedTooLow in names) == raised

  @parameterized.expand([(True, {}, False), (True, {"regenBraking": True}, True), (True, {"stockAeb": True}, True), (False, {"regenBraking": True}, False)])
  def test_pedal_let_go(self, pedal, braking, lets_go):
    events = CarEvents(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True, pedal=pedal)).update(car.CarState(**braking), car.CarState(), car.CarControl())

    assert events.contains(ET.OVERRIDE_LONGITUDINAL) == lets_go

  @parameterized.expand([
    (CAR.CHEVROLET_BOLT_CC, True, float("inf")),
    (CAR.CHEVROLET_BOLT_EUV, False, 1),
    (CAR.CHEVROLET_BOLT_EUV, True, 101),
  ])
  def test_resume_required(self, candidate, pedal, first_frame):
    car_events = CarEvents(gm_params(candidate, alpha_long=True, pedal=pedal))

    CC = car.CarControl(cruiseControl={"resume": True}, longActive=True)
    CS = car.CarState(cruiseState={"standstill": True})

    # The count starts over at each stop
    for stop in range(2):
      for frame in range(1, 103):
        names = car_events.update(CS, CS, CC).names

        assert (EventName.resumeRequired in names) == (frame >= first_frame), (stop, frame)

      assert EventName.resumeRequired not in car_events.update(car.CarState(), CS, CC).names, stop

  @parameterized.expand([(True, 21.9, True, True), (True, 22.1, True, False), (True, 21.9, False, False), (False, 21.9, True, False)])
  def test_speed_too_low(self, alpha_long, speed, cruise_enabled, raised):
    CS = car.CarState(cruiseState={"enabled": cruise_enabled}, vEgo=speed * CV.MPH_TO_MS)

    names = CarEvents(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long)).update(CS, CS, car.CarControl()).names

    assert (EventName.speedTooLow in names) == raised


class TestVCruiseHelperCCLong(OpenpilotTestCase):
  def setup_method(self):
    self.v_cruise_helper = VCruiseHelper(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True))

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


class TestVCruiseHelperOtherCars(OpenpilotTestCase):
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
    for CP in (gm_params(CAR.CHEVROLET_BOLT_CC), hyundai_params()):
      helper = VCruiseHelper(CP)
      helper.update_v_cruise(car.CarState(cruiseState={"available": True, "speed": 25.}), enabled=False, is_metric=False)

      assert helper.v_cruise_kph == 90., CP.carFingerprint
