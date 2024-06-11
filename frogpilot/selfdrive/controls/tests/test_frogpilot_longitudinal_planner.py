import numpy as np
import pytest

from cereal import custom, log
from openpilot.selfdrive.car.interfaces import ACCEL_MAX
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import get_jerk_factor, get_T_FOLLOW
from openpilot.selfdrive.controls.lib.longitudinal_planner import A_CRUISE_MIN, A_FORCE_DECEL_MIN, get_max_accel
from openpilot.selfdrive.controls.tests.test_following_distance import desired_follow_distance
from openpilot.selfdrive.test.longitudinal_maneuvers.maneuver import Maneuver
from openpilot.selfdrive.test.longitudinal_maneuvers.plant import Plant

from openpilot.frogpilot.selfdrive.controls.lib.frogpilot_longitudinal_planner import FrogPilotLongitudinalPlanner


def drive(mocker, decisions, **scenario):
  real_update = FrogPilotLongitudinalPlanner.update

  def update(self, *args):
    real_update(self, *args)
    vars(self).update(decisions)

  mocker.patch.object(FrogPilotLongitudinalPlanner, "update", update)
  _, logs = Maneuver("", 40., **scenario).evaluate()

  _, distance, distance_lead, speed, _, accel = logs.T

  return speed, accel, distance_lead - distance


def get_message(mocker, frogpilot_longitudinal_planner):
  pm = mocker.Mock()
  frogpilot_longitudinal_planner.publish(mocker.Mock(all_checks=lambda service_list: True), pm)

  _, message = pm.send.call_args.args

  return message


class TestFrogPilotLongitudinalPlanner:
  def test_forced_slowing(self, mocker):
    speed, accel, _ = drive(mocker, {"min_acceleration": -0.1, "v_cruise": 30.}, force_decel=True, initial_speed=20.)

    assert speed[-1] == 0.
    assert min(accel) == pytest.approx(A_FORCE_DECEL_MIN)

  def test_jerk_factor(self, mocker):
    hardest_jerks = []
    for jerk_factor in (0.5, 5.):
      _, accel, _ = drive(mocker, {"jerk_factor": jerk_factor}, initial_distance_lead=100., initial_speed=20., lead_relevancy=True,
                          speed_lead_values=[10., 10.])

      hardest_jerks.append(max(abs(np.diff(accel))))

    assert hardest_jerks[0] > hardest_jerks[1], hardest_jerks

  def test_max_acceleration(self, mocker):
    _, accel, _ = drive(mocker, {"max_acceleration": 1.}, initial_speed=10.)

    assert max(accel) == pytest.approx(1.)

  def test_min_acceleration(self, mocker):
    _, accel, _ = drive(mocker, {"min_acceleration": -1.}, cruise_values=[10., 10.], initial_speed=25.)

    assert min(accel) == pytest.approx(-1.)

  @pytest.mark.parametrize("experimental_mode, max_acceleration", [(False, float(get_max_accel(10.))), (True, ACCEL_MAX)])
  @pytest.mark.parametrize("personality", log.LongitudinalPersonality.schema.enumerants.values())
  def test_no_settings(self, mocker, experimental_mode, max_acceleration, personality):
    plant = Plant(e2e=experimental_mode, personality=personality, speed=10.)
    plant.step(v_cruise=20.)

    message = get_message(mocker, plant.planner.frogpilot_longitudinal_planner)

    expected = custom.FrogPilotLongitudinalPlan.new_message(jerkFactor=get_jerk_factor(personality), maxAcceleration=max_acceleration,
                                                            minAcceleration=A_CRUISE_MIN, tFollow=get_T_FOLLOW(personality), vCruise=20.)
    assert message.valid
    assert message.frogpilotLongitudinalPlan.to_dict() == expected.to_dict()

  def test_numpy_values(self, mocker):
    value = np.float64(1.)

    frogpilot_longitudinal_planner = FrogPilotLongitudinalPlanner()
    frogpilot_longitudinal_planner.update(value, value, value, None, value, value, None)

    assert set(get_message(mocker, frogpilot_longitudinal_planner).frogpilotLongitudinalPlan.to_dict().values()) == {1.}

  def test_t_follow(self, mocker):
    _, _, gap = drive(mocker, {"t_follow": 2.}, initial_distance_lead=40., initial_speed=20., lead_relevancy=True, speed_lead_values=[20., 20.])

    assert gap[-1] == pytest.approx(desired_follow_distance(20., 20., 2.), abs=1.)

  def test_v_cruise(self, mocker):
    speed, _, _ = drive(mocker, {"v_cruise": 20.}, initial_speed=25.)

    assert speed[-1] == pytest.approx(20., abs=0.1)
