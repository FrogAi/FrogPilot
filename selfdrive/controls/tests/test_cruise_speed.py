import pytest
import itertools
import numpy as np

from parameterized import parameterized_class
from cereal import log
from openpilot.selfdrive.controls.lib.drive_helpers import VCruiseHelper, V_CRUISE_MIN, V_CRUISE_MAX, V_CRUISE_INITIAL, IMPERIAL_INCREMENT, V_CRUISE_UNSET, \
                                                           CRUISE_LONG_PRESS
from cereal import car
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.test.longitudinal_maneuvers.maneuver import Maneuver

ButtonEvent = car.CarState.ButtonEvent
ButtonType = car.CarState.ButtonEvent.Type


def run_cruise_simulation(cruise, e2e, personality, t_end=20.):
  man = Maneuver(
    '',
    duration=t_end,
    initial_speed=max(cruise - 1., 0.0),
    lead_relevancy=True,
    initial_distance_lead=100,
    cruise_values=[cruise],
    prob_lead_values=[0.0],
    breakpoints=[0.],
    e2e=e2e,
    personality=personality,
  )
  valid, output = man.evaluate()
  assert valid
  return output[-1, 3]


@parameterized_class(("e2e", "personality", "speed"), itertools.product(
                      [True, False], # e2e
                      log.LongitudinalPersonality.schema.enumerants, # personality
                      [5,35])) # speed
class TestCruiseSpeed:
  def test_cruise_speed(self):
    print(f'Testing {self.speed} m/s')
    cruise_speed = float(self.speed)

    simulation_steady_state = run_cruise_simulation(cruise_speed, self.e2e, self.personality)
    assert simulation_steady_state == pytest.approx(cruise_speed, abs=.01), f'Did not reach {self.speed} m/s'


class TestInitialCruiseSpeed:
  def test_setting(self):
    CarInterface, CarController, CarState = interfaces[HONDA.HONDA_CIVIC]
    CP = CarInterface.get_non_essential_params(HONDA.HONDA_CIVIC)
    CP.pcmCruise = False

    Params().put("InitialCruiseSpeedKph", "80")

    controls = Controls(CI=CarInterface(CP, CarController, CarState))
    controls.events.clear()
    controls.events.add(car.CarEvent.EventName.buttonEnable)
    controls.state_transition(car.CarState(cruiseState={"available": True}, vEgo=10.))

    assert controls.v_cruise_helper.v_cruise_kph == 80


# TODO: test pcmCruise
@parameterized_class(('pcm_cruise',), [(False,)])
class TestVCruiseHelper:
  def setup_method(self):
    self.CP = car.CarParams(pcmCruise=self.pcm_cruise)
    self.v_cruise_helper = VCruiseHelper(self.CP)
    self.reset_cruise_speed_state()

  def reset_cruise_speed_state(self):
    # Two resets previous cruise speed
    for _ in range(2):
      self.v_cruise_helper.update_v_cruise(car.CarState(cruiseState={"available": False}), enabled=False, is_metric=False)

  def enable(self, v_ego, initial_speed=V_CRUISE_INITIAL):
    # Simulates user pressing set with a current speed
    self.v_cruise_helper.initialize_v_cruise(car.CarState(vEgo=v_ego), initial_speed)

  def test_adjust_speed(self):
    """
    Asserts speed changes on falling edges of buttons.
    """

    self.enable(V_CRUISE_INITIAL * CV.KPH_TO_MS)

    for btn in (ButtonType.accelCruise, ButtonType.decelCruise):
      for pressed in (True, False):
        CS = car.CarState(cruiseState={"available": True})
        CS.buttonEvents = [ButtonEvent(type=btn, pressed=pressed)]

        self.v_cruise_helper.update_v_cruise(CS, enabled=True, is_metric=False)
        assert pressed == (self.v_cruise_helper.v_cruise_kph == self.v_cruise_helper.v_cruise_kph_last)

  def test_rising_edge_enable(self):
    """
    Some car interfaces may enable on rising edge of a button,
    ensure we don't adjust speed if enabled changes mid-press.
    """

    # NOTE: enabled is always one frame behind the result from button press in controlsd
    for enabled, pressed in ((False, False),
                             (False, True),
                             (True, False)):
      CS = car.CarState(cruiseState={"available": True})
      CS.buttonEvents = [ButtonEvent(type=ButtonType.decelCruise, pressed=pressed)]
      self.v_cruise_helper.update_v_cruise(CS, enabled=enabled, is_metric=False)
      if pressed:
        self.enable(V_CRUISE_INITIAL * CV.KPH_TO_MS)

      # Expected diff on enabling. Speed should not change on falling edge of pressed
      assert not pressed == self.v_cruise_helper.v_cruise_kph == self.v_cruise_helper.v_cruise_kph_last

  def test_resume_in_standstill(self):
    """
    Asserts we don't increment set speed if user presses resume/accel to exit cruise standstill.
    """

    self.enable(0)

    for standstill in (True, False):
      for pressed in (True, False):
        CS = car.CarState(cruiseState={"available": True, "standstill": standstill})
        CS.buttonEvents = [ButtonEvent(type=ButtonType.accelCruise, pressed=pressed)]
        self.v_cruise_helper.update_v_cruise(CS, enabled=True, is_metric=False)

        # speed should only update if not at standstill and button falling edge
        should_equal = standstill or pressed
        assert should_equal == (self.v_cruise_helper.v_cruise_kph == self.v_cruise_helper.v_cruise_kph_last)

  def test_set_gas_pressed(self):
    """
    Asserts pressing set while enabled with gas pressed sets
    the speed to the maximum of vEgo and current cruise speed.
    """

    for v_ego in np.linspace(0, 100, 101):
      self.reset_cruise_speed_state()
      self.enable(V_CRUISE_INITIAL * CV.KPH_TO_MS)

      # first decrement speed, then perform gas pressed logic
      expected_v_cruise_kph = self.v_cruise_helper.v_cruise_kph - IMPERIAL_INCREMENT
      expected_v_cruise_kph = max(expected_v_cruise_kph, v_ego * CV.MS_TO_KPH)  # clip to min of vEgo
      expected_v_cruise_kph = float(np.clip(round(expected_v_cruise_kph, 1), V_CRUISE_MIN, V_CRUISE_MAX))

      CS = car.CarState(vEgo=float(v_ego), gasPressed=True, cruiseState={"available": True})
      for pressed in (True, False):
        CS.buttonEvents = [ButtonEvent(type=ButtonType.decelCruise, pressed=pressed)]
        self.v_cruise_helper.update_v_cruise(CS, enabled=True, is_metric=False)

      assert expected_v_cruise_kph == self.v_cruise_helper.v_cruise_kph

  def test_initial_speed(self):
    for initial_speed, v_ego_kph, v_cruise_kph in ((V_CRUISE_INITIAL, 20, V_CRUISE_INITIAL), (100, 20, 100), (100, 120, 120)):
      self.reset_cruise_speed_state()
      self.enable(v_ego_kph * CV.KPH_TO_MS, initial_speed)
      assert self.v_cruise_helper.v_cruise_kph == v_cruise_kph, (initial_speed, v_ego_kph)

  def test_initialize_v_cruise(self):
    """
    Asserts allowed cruise speeds on enabling with SET.
    """

    for v_ego in np.linspace(0, 100, 101):
      self.reset_cruise_speed_state()
      assert not self.v_cruise_helper.v_cruise_initialized

      self.enable(float(v_ego))
      assert V_CRUISE_INITIAL <= self.v_cruise_helper.v_cruise_kph <= V_CRUISE_MAX
      assert self.v_cruise_helper.v_cruise_initialized

  @pytest.mark.parametrize("released", [False, True])
  def test_button_hold_across_unavailability(self, released):
    button = ButtonType.accelCruise
    cruise = self.v_cruise_helper
    CS = car.CarState(cruiseState={"available": True})
    cruise.initialize_v_cruise(CS, V_CRUISE_INITIAL)
    CS.buttonEvents = [ButtonEvent(type=button, pressed=True)]
    cruise.update_v_cruise(CS, enabled=True, is_metric=True)
    CS.buttonEvents = []
    for _ in range(CRUISE_LONG_PRESS - 2):
      cruise.update_v_cruise(CS, enabled=True, is_metric=True)

    release = ButtonEvent(type=button, pressed=False)
    CS.cruiseState.available = False
    CS.buttonEvents = [release] if released else []
    cruise.update_v_cruise(CS, enabled=True, is_metric=True)
    assert cruise.button_timers[button] == 0

    # Availability can return while openpilot is still on
    CS.cruiseState.available = True
    CS.buttonEvents = []
    cruise.update_v_cruise(CS, enabled=True, is_metric=True)
    assert cruise.v_cruise_kph == cruise.v_cruise_cluster_kph == V_CRUISE_UNSET

    cruise.update_v_cruise(CS, enabled=False, is_metric=True)
    cruise.update_v_cruise(CS, enabled=True, is_metric=True)
    cruise.initialize_v_cruise(CS, V_CRUISE_INITIAL)
    for _ in range(CRUISE_LONG_PRESS):
      cruise.update_v_cruise(CS, enabled=True, is_metric=True)

    if not released:
      CS.buttonEvents = [release]
      cruise.update_v_cruise(CS, enabled=True, is_metric=True)
    assert cruise.v_cruise_kph == cruise.v_cruise_cluster_kph == V_CRUISE_INITIAL

  def test_uninitialized_cruise_ignores_button_release(self):
    CS = car.CarState(cruiseState={"available": True})
    for pressed in (True, False):
      CS.buttonEvents = [ButtonEvent(type=ButtonType.accelCruise, pressed=pressed)]
      self.v_cruise_helper.update_v_cruise(CS, enabled=True, is_metric=True)
    assert self.v_cruise_helper.v_cruise_kph == self.v_cruise_helper.v_cruise_cluster_kph == V_CRUISE_UNSET


class TestCruiseWhileOff:
  def helper(self, brand, mph=45):
    helper = VCruiseHelper(car.CarParams(pcmCruise=False, carName=brand))
    if mph:
      helper.initialize_v_cruise(car.CarState(vEgo=mph * CV.MPH_TO_MS), V_CRUISE_INITIAL)
    return helper

  def press(self, helper, button, enabled=False, frames=5, **state):
    for frame in range(frames + 1):
      CS = car.CarState(cruiseState={"available": True}, **state)
      if frame in (0, frames):
        CS.buttonEvents = [ButtonEvent(type=button, pressed=frame == 0)]
      helper.update_v_cruise(CS, enabled=enabled, is_metric=False)

  def test_volkswagen(self):
    helper = self.helper("volkswagen")
    start = helper.v_cruise_kph
    self.press(helper, ButtonType.accelCruise)
    assert helper.v_cruise_kph == round(start + 1.6, 1)
    for _ in range(2):
      self.press(helper, ButtonType.decelCruise)
    assert helper.v_cruise_kph == round(start - 1.6, 1)

  def test_gas_never_raises_it_while_off(self):
    helper = self.helper("volkswagen")
    start = helper.v_cruise_kph
    self.press(helper, ButtonType.decelCruise, gasPressed=True, vEgo=65 * CV.MPH_TO_MS)
    assert helper.v_cruise_kph == round(start - 1.6, 1)

  def test_nothing_set(self):
    helper = self.helper("volkswagen", mph=None)
    self.press(helper, ButtonType.accelCruise)
    assert helper.v_cruise_kph == V_CRUISE_UNSET

  def test_other_brands(self):
    helper = self.helper("toyota")
    start = helper.v_cruise_kph
    self.press(helper, ButtonType.accelCruise)
    assert helper.v_cruise_kph == start

  def test_never_climbs_by_itself(self):
    # held as cruise turns off, and let go meanwhile
    helper = self.helper("volkswagen")
    CS = car.CarState(cruiseState={"available": True})
    CS.buttonEvents = [ButtonEvent(type=ButtonType.accelCruise, pressed=True)]
    helper.update_v_cruise(CS, enabled=False, is_metric=False)
    for _ in range(20):
      helper.update_v_cruise(car.CarState(cruiseState={"available": False}), enabled=False, is_metric=False)
    helper.initialize_v_cruise(car.CarState(vEgo=45 * CV.MPH_TO_MS), V_CRUISE_INITIAL)
    start = helper.v_cruise_kph
    for _ in range(600):
      helper.update_v_cruise(car.CarState(cruiseState={"available": True}), enabled=True, is_metric=False)
    assert helper.v_cruise_kph == start


class TestCruiseLimit:
  def shown(self, kph, cluster_kph, op_long=True):
    helper = VCruiseHelper(car.CarParams(pcmCruise=True, openpilotLongitudinalControl=op_long))
    speed = kph if kph in (0, -1) else kph * CV.KPH_TO_MS
    CS = car.CarState(cruiseState={"available": True, "speed": speed, "speedCluster": cluster_kph * CV.KPH_TO_MS})
    helper.update_v_cruise(CS, enabled=True, is_metric=False)
    return round(helper.v_cruise_kph, 1), round(helper.v_cruise_cluster_kph, 1)

  def test_shows_what_openpilot_holds(self):
    assert self.shown(100, 103) == (100, 103)
    assert self.shown(144, 148) == (144, 148)
    assert self.shown(180, 183.6) == (V_CRUISE_MAX, round(V_CRUISE_MAX * 1.02, 1))

  def test_nothing_set(self):
    assert self.shown(0, 0) == (V_CRUISE_UNSET, V_CRUISE_UNSET)
    assert self.shown(-1, -1) == (-1, -1)
    assert self.shown(255, 255) == (255, 255)

  def test_stock_cruise(self):
    assert self.shown(180, 185, op_long=False) == (180, 185)
