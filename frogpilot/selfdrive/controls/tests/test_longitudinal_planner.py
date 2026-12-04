import numpy as np
import pytest

import cereal.messaging as messaging

from cereal import log
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
from openpilot.selfdrive.modeld.constants import ModelConstants

V_EGO = 25.


# Holds the car at one speed, on an open road or while it closes in on a slower lead
def drive(planner, experimental_mode, frames, a_ego=0., angle_offset=0., d_rel=None, force_decel=False, steering_angle=0., v_ego=V_EGO, v_lead=0.):
  sm = {service: getattr(messaging.new_message(service), service) for service in ("carState", "controlsState", "liveParameters", "modelV2", "radarState")}
  sm["carState"].aEgo = a_ego
  sm["carState"].steeringAngleDeg = steering_angle
  sm["carState"].vEgo = v_ego
  sm["controlsState"].enabled = True
  sm["controlsState"].experimentalMode = experimental_mode
  sm["controlsState"].forceDecel = force_decel
  sm["controlsState"].longControlState = LongCtrlState.pid
  sm["controlsState"].vCruise = 120.
  sm["liveParameters"].angleOffsetDeg = angle_offset
  sm["modelV2"].acceleration = log.XYZTData.new_message(x=[0.] * ModelConstants.IDX_N)
  sm["modelV2"].position = log.XYZTData.new_message(x=[v_ego * float(t) for t in ModelConstants.T_IDXS])
  sm["modelV2"].velocity = log.XYZTData.new_message(x=[v_ego] * ModelConstants.IDX_N)

  plans = []
  for frame in range(frames):
    if d_rel is not None:
      lead = {"dRel": d_rel - (v_ego - v_lead) * frame * DT_MDL, "modelProb": 1., "status": True, "vLead": v_lead}
      sm["radarState"].leadOne = log.RadarState.LeadData.new_message(**lead)

    planner.update(sm)
    plans.append((planner.output_a_target, planner.fcw))

  return np.array(plans).T


def get_planner(**car_params):
  CP = CarInterface.get_non_essential_params(CAR.HONDA_CIVIC)
  CP.openpilotLongitudinalControl = True

  for param, value in car_params.items():
    setattr(CP, param, value)

  return LongitudinalPlanner(CP, init_v=V_EGO)


class TestLongitudinalPlanner:
  def test_actuator_delay(self):
    late = drive(get_planner(longitudinalActuatorDelay=0.5), False, 20, d_rel=60., v_lead=10.)[0]
    quick = drive(get_planner(longitudinalActuatorDelay=0.15), False, 20, d_rel=60., v_lead=10.)[0]

    # A car that answers later is asked to brake earlier
    assert np.all(late[:5] < quick[:5] - 0.02)

  def test_experimental_mode_warning(self):
    chill = np.argmax(drive(get_planner(), False, 100, d_rel=120., v_lead=5.)[1])
    experimental = np.argmax(drive(get_planner(), True, 100, d_rel=120., v_lead=5.)[1])

    assert 0 < experimental < chill

  def test_turn_limit(self):
    for angle_offset, accel in ((0., 0.), (8., 0.8)):
      accels = drive(get_planner(), False, 60, angle_offset=angle_offset, steering_angle=8.)[0]

      assert accels[-1] == pytest.approx(accel, abs=0.05), angle_offset

  def test_unresponsive_driver(self):
    assert drive(get_planner(), False, 60, force_decel=True)[0][-1] == pytest.approx(-1.2, abs=0.01)
