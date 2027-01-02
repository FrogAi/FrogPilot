import openpilot.cereal.messaging as messaging

from opendbc.car.car_helpers import interfaces
from opendbc.car.gm.values import CAR
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.psa.values import CAR as PSA
from opendbc.car.structs import car
from openpilot.cereal import custom
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.frogpilot_car_events import FrogPilotCarEvents
from openpilot.frogpilot.selfdrive.car.tests.test_honda_pedal import honda_params
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params

EventName = custom.FrogPilotOnroadEvent.OnroadEvent.EventName


class TestCruiseStillOn(OpenpilotTestCase):
  @parameterized.expand([(HONDA.HONDA_CIVIC, False), (PSA.PSA_PEUGEOT_208, True)])
  def test_openpilot_turns_off(self, candidate, alerts):
    car_events = FrogPilotCarEvents(interfaces[candidate].get_non_essential_params(candidate))

    sm = messaging.SubMaster(["pandaStates"])

    # Last, the driver turns the car's cruise off and on again
    for cruise, enabled, alert in ((True, True, False), (True, False, alerts), (False, False, False), (True, False, False)):
      CS = car.CarState(cruiseState={"enabled": cruise})

      events = car_events.update(custom.FrogPilotCarState.new_message(), CS, enabled, False, sm)

      assert (EventName.cruiseStillOn in events.names) == alert, (cruise, enabled)


class TestPedalBrakeHold(OpenpilotTestCase):
  def test_cars(self):
    sm = messaging.SubMaster(["pandaStates"])

    for pedal in (False, True):
      car_events = FrogPilotCarEvents(honda_params(HONDA.HONDA_CIVIC, pedal=pedal))

      events = car_events.update(custom.FrogPilotCarState.new_message(), car.CarState(brakeHoldActive=True), False, False, sm)

      assert (EventName.pedalBrakeHold in events.names) == pedal, pedal


class TestPedalFault(OpenpilotTestCase):
  def test_delay(self):
    car_events = FrogPilotCarEvents(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True))

    sm = messaging.SubMaster(["longitudinalPlan", "pandaStates"])

    # A fault that clears, or one in another safety mode, starts the count over
    for frames, faulted, safety_model, alert in ((99, True, "gm", False), (1, False, "gm", False), (99, True, "gm", False), (1, True, "noOutput", False),
                                                 (99, True, "gm", False), (1, True, "gm", True)):
      sm.update_msgs(0., [messaging.new_message(None, pandaStates=[{"safetyModel": safety_model}]).as_reader()])

      for _ in range(frames):
        events = car_events.update(custom.FrogPilotCarState.new_message(pedalFaulted=faulted), car.CarState(), False, False, sm)

      assert (EventName.pedalFault in events.names) == alert, (frames, faulted, safety_model)


class TestRegenLimited(OpenpilotTestCase):
  def limited(self, CP, a_target=-0.61, gas=0., long_active=True, v_ego=1.01):
    sm = messaging.SubMaster(["carOutput", "longitudinalPlan"])
    sm.update_msgs(0., [messaging.new_message(None, carOutput={"actuatorsOutput": {"gas": gas}}).as_reader(),
                        messaging.new_message(None, longitudinalPlan={"aTarget": a_target}).as_reader()])

    CS = car.CarState(aEgo=-0.5, vEgo=v_ego)

    return EventName.regenLimited in FrogPilotCarEvents(CP).update(custom.FrogPilotCarState.new_message(), CS, long_active, long_active, sm).names

  @parameterized.expand([
    ({}, True),
    ({"a_target": -0.59}, False),
    ({"gas": 0.0011}, False),
    ({"long_active": False}, False),
    ({"v_ego": 0.99}, False),
  ])
  def test_conditions(self, conditions, limited):
    assert self.limited(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True), **conditions) == limited

  def test_other_cars(self):
    # The Civic has a flag that stands for the pedal on GM
    for CP in (gm_params(CAR.CHEVROLET_BOLT_EUV, alpha_long=True), honda_params(HONDA.HONDA_CIVIC)):
      assert not self.limited(CP), CP.carFingerprint
