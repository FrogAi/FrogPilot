from cereal import car, log
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.controls.lib.desire_helper import LANE_CHANGE_SPEED_MIN, DesireHelper

Desire = log.Desire
LaneChangeDirection = log.LaneChangeDirection
LaneChangeState = log.LaneChangeState

LEFT = {"leftBlinker": True}
LEFT_PRESS = {"leftBlinker": True, "steeringPressed": True, "steeringTorque": 1.}
RIGHT = {"rightBlinker": True}
RIGHT_PRESS = {"rightBlinker": True, "steeringPressed": True, "steeringTorque": -1.}


class LaneChangeDriver:
  def __init__(self):
    self.helper = DesireHelper()

  def step(self, active=True, lane_change_prob=1., seconds=DT_MDL, v_ego=LANE_CHANGE_SPEED_MIN + 0.1, **car_state):
    for _ in range(round(seconds / DT_MDL)):
      self.helper.update(car.CarState(vEgo=v_ego, **car_state), active, lane_change_prob)

    return self.helper.lane_change_state


class TestLaneChange:
  def test_blindspot(self):
    driver = LaneChangeDriver()
    driver.step(**LEFT)

    assert driver.step(leftBlindspot=True, **LEFT_PRESS) == LaneChangeState.preLaneChange
    assert driver.step(**LEFT_PRESS) == LaneChangeState.laneChangeStarting

  def test_blinker_before_engage(self):
    driver = LaneChangeDriver()

    assert driver.step(active=False, **LEFT) == LaneChangeState.off
    assert driver.step(**LEFT) == LaneChangeState.preLaneChange

  def test_direction(self):
    cases = [
      (LEFT, LaneChangeDirection.left, LEFT_PRESS, Desire.laneChangeLeft),
      (RIGHT, LaneChangeDirection.right, RIGHT_PRESS, Desire.laneChangeRight),
    ]

    for blinker, direction, press, desire in cases:
      driver = LaneChangeDriver()
      driver.step(**blinker)

      assert driver.helper.lane_change_direction == direction, blinker
      assert driver.step(**press) == LaneChangeState.laneChangeStarting, press
      assert driver.helper.desire == desire, press

  def test_finish(self):
    for blinker, state in ((LEFT, LaneChangeState.preLaneChange), ({}, LaneChangeState.off)):
      driver = LaneChangeDriver()
      driver.step(**LEFT)
      driver.step(**LEFT_PRESS)

      assert driver.step(lane_change_prob=0., seconds=0.4, **blinker) == LaneChangeState.laneChangeStarting
      assert driver.step(lane_change_prob=0., seconds=0.2, **blinker) == state, blinker
      assert driver.helper.desire == Desire.none

  def test_press_through_engage(self):
    driver = LaneChangeDriver()
    driver.step(active=False, **LEFT_PRESS)

    assert driver.step(seconds=1., **LEFT_PRESS) == LaneChangeState.preLaneChange

    driver.step(**LEFT)

    assert driver.step(**LEFT_PRESS) == LaneChangeState.laneChangeStarting

  def test_speed(self):
    driver = LaneChangeDriver()

    assert driver.step(v_ego=LANE_CHANGE_SPEED_MIN - 0.1, **LEFT) == LaneChangeState.off

  def test_timeout(self):
    driver = LaneChangeDriver()
    driver.step(**LEFT)

    assert driver.step(seconds=10., **LEFT_PRESS) == LaneChangeState.laneChangeStarting
    assert driver.step(seconds=0.2, **LEFT_PRESS) == LaneChangeState.off
