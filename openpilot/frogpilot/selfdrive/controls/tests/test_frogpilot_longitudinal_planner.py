import numpy as np

from unittest import mock

from opendbc.car.interfaces import ACCEL_MAX
from openpilot.cereal import custom, log
from openpilot.common.parameterized import parameterized
from openpilot.common.realtime import DT_MDL
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import get_jerk_factor, get_T_FOLLOW
from openpilot.selfdrive.controls.lib.longitudinal_planner import A_CRUISE_MIN, A_FORCE_DECEL_MIN
from openpilot.selfdrive.controls.tests.test_following_distance import desired_follow_distance
from openpilot.selfdrive.test.longitudinal_maneuvers.maneuver import Maneuver

from openpilot.frogpilot.selfdrive.controls.lib.frogpilot_longitudinal_planner import FrogPilotLongitudinalPlanner


def drive(decisions, **scenario):
  real_update = FrogPilotLongitudinalPlanner.update

  def update(self, *args):
    real_update(self, *args)
    vars(self).update(decisions)

  with mock.patch.object(FrogPilotLongitudinalPlanner, "update", update):
    _, logs = Maneuver("", 40., **scenario).evaluate()

  _, _, _, speed, _, accel, gap = logs.T

  return speed, accel, gap


class TestFrogPilotLongitudinalPlanner(OpenpilotTestCase):
  def test_forced_slowing(self):
    speed, accel, _ = drive({"min_acceleration": -0.1, "v_cruise": 30.}, force_decel=True, initial_speed=20.)

    assert speed[-1] == 0.
    self.assertAlmostEqual(min(accel), A_FORCE_DECEL_MIN)

  def test_jerk_factor(self):
    hardest_jerks = []
    for jerk_factor in (0.5, 5.):
      _, accel, _ = drive({"jerk_factor": jerk_factor}, initial_distance_lead=100., initial_speed=20., lead_relevancy=True, speed_lead_values=[10., 10.])

      hardest_jerks.append(max(abs(np.diff(accel))))

    assert hardest_jerks[0] > hardest_jerks[1], hardest_jerks

  def test_max_acceleration(self):
    _, accel, _ = drive({"max_acceleration": 1.}, initial_speed=10.)

    self.assertAlmostEqual(max(accel), 1.)

  def test_min_acceleration(self):
    _, accel, _ = drive({"min_acceleration": -1.}, cruise_values=[10., 10.], initial_speed=25.)

    self.assertAlmostEqual(min(accel), -1.)

  @parameterized.expand([(personality,) for personality in log.LongitudinalPersonality.schema.enumerants.values()])
  def test_no_settings(self, personality):
    maneuver = Maneuver("", DT_MDL, cruise_values=[20., 20.], personality=personality)
    maneuver.evaluate()

    pm = mock.Mock()
    maneuver.planner.frogpilot_longitudinal_planner.publish(mock.Mock(all_checks=lambda: True), pm)

    _, message = pm.send.call_args.args

    expected = custom.FrogPilotLongitudinalPlan.new_message(jerkFactor=get_jerk_factor(personality), maxAcceleration=ACCEL_MAX, minAcceleration=A_CRUISE_MIN,
                                                            tFollow=get_T_FOLLOW(personality), vCruise=20.)
    assert message.valid
    assert message.frogpilotLongitudinalPlan.to_dict() == expected.to_dict()

  def test_numpy_values(self):
    planner = FrogPilotLongitudinalPlanner()
    planner.update(np.float64(1.), np.float64(1.), np.float64(-1.), None, np.float64(1.), np.float64(1.), None)

    pm = mock.Mock()
    planner.publish(mock.Mock(all_checks=lambda: True), pm)

    pm.send.assert_called_once()

  def test_t_follow(self):
    _, _, gap = drive({"t_follow": 2.}, initial_distance_lead=40., initial_speed=20., lead_relevancy=True, speed_lead_values=[20., 20.])

    self.assertAlmostEqual(gap[-1], desired_follow_distance(20., 20., 2.), delta=1.)

  def test_v_cruise(self):
    speed, _, _ = drive({"v_cruise": 20.}, initial_speed=25.)

    self.assertAlmostEqual(speed[-1], 20., delta=0.1)
