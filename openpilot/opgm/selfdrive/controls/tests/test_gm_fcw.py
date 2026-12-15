import openpilot.cereal.messaging as messaging

from unittest import mock

from opendbc.car.gm.carcontroller import CANCEL_ACCEL
from opendbc.car.gm.values import CAR, GMFlags
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.structs import car
from openpilot.common.constants import CV
from openpilot.common.parameterized import parameterized
from openpilot.common.realtime import DT_MDL
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
from openpilot.selfdrive.modeld.constants import ModelConstants

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params

CLOSE_LEAD_DISTANCE = 14.
GENTLE_LEAD_DISTANCE = 17.  # m, stock's planner treats a gentle lead closer than this as farther away
LEAD_DISTANCE = 150.

CAR_SPEED = 25.
CLOSE_LEAD_SPEED = 15.
GENTLE_LEAD_SPEED = 20.
STEADY_LEAD_SPEED = 10.

# 1.04 s to start braking (NHTSA 2024-27447) and half of the 3.9 s it takes to lose 15 m/s at 3.86 m/s^2 (Bosetti 2014, Table 5)
WARNING_TIME = 3.  # s


def approach(CP, lead_speed, car_accel=0., enabled=True, frames=None, lead_distance=LEAD_DISTANCE, model_accel=0., model_stop=False):
  if frames is None:
    frames = int(lead_distance / (CAR_SPEED - lead_speed) / DT_MDL)

  services = ["carState", "controlsState", "modelV2", "radarState", "selfdriveState", "vehicleParameters"]

  messages = {service: messaging.new_message(service) for service in services}

  car_state = messages["carState"].carState
  car_state.aEgo = car_accel
  car_state.vCruise = CAR_SPEED * CV.MS_TO_KPH
  car_state.vEgo = CAR_SPEED

  if enabled:
    messages["controlsState"].controlsState.longControlState = LongCtrlState.pid
  else:
    messages["controlsState"].controlsState.longControlState = LongCtrlState.off

  model_v2 = messages["modelV2"].modelV2
  model_v2.action.desiredAcceleration = model_accel
  model_v2.action.shouldStop = model_stop

  for model_lead in model_v2.init("leadsV3", len(ModelConstants.LEAD_T_OFFSETS)):
    model_lead.a = [0.] * len(ModelConstants.LEAD_T_IDXS)

  lead = messages["radarState"].radarState.leadOne
  lead.modelProb = 1.
  lead.present = True
  lead.vLead = lead_speed

  messages["selfdriveState"].selfdriveState.enabled = enabled

  planner = LongitudinalPlanner(CP, init_v=CAR_SPEED)

  pm = mock.Mock()
  sm = messaging.SubMaster(services)

  plans = []
  for frame in range(frames):
    lead.dRel = lead_distance - (CAR_SPEED - lead_speed) * frame * DT_MDL

    sm.update_msgs(0., [message.as_reader() for message in messages.values()])

    planner.update(sm)
    planner.publish(sm, pm)

    _, message = pm.send.call_args.args
    plan = message.longitudinalPlan

    plans.append((plan.fcw, list(plan.speeds), plan.aTarget, plan.shouldStop))

  return plans


class TestGMPlannerFCW(OpenpilotTestCase):
  @parameterized.expand([
    (CAR.CHEVROLET_BOLT_CC, False, False, -3.5),
    (CAR.CHEVROLET_BOLT_CC, False, True, -2.),
    (CAR.CHEVROLET_BOLT_CC, True, False, -0.9),
    (CAR.CHEVROLET_EQUINOX_CC, True, False, -0.3),
    (CAR.CHEVROLET_VOLT_CC, True, False, -0.3),
  ])
  def test_braking_limit(self, candidate, alpha_long, pedal, hardest):
    plans = approach(gm_params(candidate, alpha_long, pedal=pedal), STEADY_LEAD_SPEED)

    self.assertAlmostEqual(min(accel for fcw, _, accel, _ in plans if not fcw), hardest, delta=0.05)

  # openpilot turns on with the plan it made while off
  @parameterized.expand([(False, True), (True, False)])
  def test_engage_slowing(self, pedal, holds_speed):
    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True, pedal=pedal), CAR_SPEED, car_accel=-1., enabled=False, frames=1)

    assert (plans[0][2] > CANCEL_ACCEL) == holds_speed

  # Cruise can't slow the car any more near its lowest set speed, so openpilot turns off there and still warns
  def test_hand_back(self):
    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True), STEADY_LEAD_SPEED, enabled=False)

    assert any(fcw for fcw, *_ in plans)

  @parameterized.expand([(False, -0.9), (True, -3.)])
  def test_model_plan(self, pedal, expected_accel):
    (plan,) = approach(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True, pedal=pedal), STEADY_LEAD_SPEED, frames=1, model_accel=-3., model_stop=True)

    _, _, accel, stop = plan

    self.assertAlmostEqual(accel, expected_accel, places=5)
    assert stop

  def test_model_plan_limit(self):
    CP = gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True)

    plans = [[speeds for _, speeds, *_ in approach(CP, STEADY_LEAD_SPEED, model_accel=accel)] for accel in (-2., -3.5)]

    assert plans[0] == plans[1]

  def test_other_cars(self):
    # GM's flags mean something else on other brands
    CP = car.CarParams(carFingerprint=HONDA.HONDA_CIVIC, flags=GMFlags.PEDAL_LONG.value, openpilotLongitudinalControl=True)

    assert approach(CP, STEADY_LEAD_SPEED) == approach(car.CarParams(openpilotLongitudinalControl=True), STEADY_LEAD_SPEED)

  # A car that cuts in closer than regen can slow for
  def test_pedal_close_lead(self):
    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True), CLOSE_LEAD_SPEED, lead_distance=CLOSE_LEAD_DISTANCE)

    assert any(fcw for fcw, *_ in plans)

  def test_pedal_gentle_lead(self):
    frames = int((LEAD_DISTANCE - GENTLE_LEAD_DISTANCE) / (CAR_SPEED - GENTLE_LEAD_SPEED) / DT_MDL)

    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True), GENTLE_LEAD_SPEED, frames=frames)

    assert not any(fcw for fcw, *_ in plans)

  @parameterized.expand([(False, True), (True, False)])
  def test_plan_start_speed(self, pedal, starts_at_car_speed):
    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True, pedal=pedal), 0.)

    assert all(abs(speeds[0] - CAR_SPEED) < 0.01 for _, speeds, *_ in plans) == starts_at_car_speed

  def test_steering_only(self):
    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC), STEADY_LEAD_SPEED)

    assert any(fcw for fcw, *_ in plans)

  def test_warning_time(self):
    plans = approach(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True), STEADY_LEAD_SPEED)

    assert any(fcw for fcw, *_ in plans[:-int(WARNING_TIME / DT_MDL)])
