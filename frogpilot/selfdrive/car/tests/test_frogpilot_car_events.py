import cereal.messaging as messaging

from parameterized import parameterized

from cereal import car, custom
from openpilot.selfdrive.car.gm.values import CAR
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.car.psa.interface import CarInterface as PSAInterface
from openpilot.selfdrive.car.psa.values import CAR as PSA

from openpilot.frogpilot.selfdrive.car.frogpilot_car_events import FrogPilotCarEvents
from openpilot.frogpilot.selfdrive.car.tests.test_honda_pedal import honda_params
from openpilot.opgm.selfdrive.controls.tests.test_gm_cruise import gm_params

EventName = custom.FrogPilotOnroadEvent.OnroadEvent.EventName


class TestBrakingUnavailable:
  @parameterized.expand([("drive", False, True), ("drive", True, False), ("low", False, False)])
  def test_gears(self, gear, single_pedal_mode, unavailable):
    sm = {"longitudinalPlan": messaging.new_message("longitudinalPlan").longitudinalPlan}

    car_events = FrogPilotCarEvents(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True))

    events = car_events.update(custom.FrogPilotCarState.new_message(singlePedalMode=single_pedal_mode), car.CarState(gearShifter=gear), False, False, sm)

    assert (EventName.brakingUnavailable in events.names) == unavailable


class TestCruiseStillOn:
  def test_openpilot_turns_off(self):
    sm = messaging.SubMaster(["pandaStates"])

    for CP, alerts in ((honda_params(HONDA.HONDA_CIVIC), False), (PSAInterface.get_non_essential_params(PSA.PSA_PEUGEOT_508), True)):
      car_events = FrogPilotCarEvents(CP)

      # Last, the driver turns the car's cruise off and on again
      for cruise, enabled, alert in ((True, True, False), (True, False, alerts), (False, False, False), (True, False, False)):
        CS = car.CarState(cruiseState={"enabled": cruise})

        events = car_events.update(custom.FrogPilotCarState.new_message(), CS, enabled, False, sm)

        assert (EventName.cruiseStillOn in events.names) == alert, (CP.carFingerprint, cruise, enabled)


class TestPedalBrakeHold:
  def test_cars(self):
    sm = messaging.SubMaster(["pandaStates"])

    for pedal in (False, True):
      car_events = FrogPilotCarEvents(honda_params(HONDA.HONDA_CIVIC, pedal=pedal))

      events = car_events.update(custom.FrogPilotCarState.new_message(), car.CarState(brakeHoldActive=True), False, False, sm)

      assert (EventName.pedalBrakeHold in events.names) == pedal, pedal


class TestPedalFault:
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


class TestRegenLimited:
  def limited(self, CP, a_target=-0.81, gas=0., long_active=True, v_ego=1.01):
    sm = messaging.SubMaster(["carOutput", "longitudinalPlan"])
    sm.update_msgs(0., [messaging.new_message(None, carOutput={"actuatorsOutput": {"gas": gas}}).as_reader(),
                        messaging.new_message(None, longitudinalPlan={"aTarget": a_target}).as_reader()])

    CS = car.CarState(aEgo=-0.5, vEgo=v_ego)

    return EventName.regenLimited in FrogPilotCarEvents(CP).update(custom.FrogPilotCarState.new_message(), CS, long_active, long_active, sm).names

  @parameterized.expand([
    ({}, True),
    ({"a_target": -0.79}, False),
    ({"gas": 0.0011}, False),
    ({"long_active": False}, False),
    ({"v_ego": 0.99}, False),
  ])
  def test_conditions(self, conditions, limited):
    assert self.limited(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True), **conditions) == limited

  def test_other_cars(self):
    # The Civic has a flag that stands for the pedal on GM
    for CP in (gm_params(CAR.CHEVROLET_BOLT_EUV, experimental_long=True), honda_params(HONDA.HONDA_CIVIC)):
      assert not self.limited(CP), CP.carFingerprint
