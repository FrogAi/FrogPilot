import itertools

import cereal.messaging as messaging

from parameterized import parameterized

from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.gm.values import CAR

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import GMCar
from openpilot.opgm.selfdrive.controls.tests.test_gm_cruise import gm_params


class TestFrogPilotCarState:
  # A lost pedal is only told apart while the car's CAN is invalid
  def test_sent_with_invalid_can(self):
    car = GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True)

    card = Car(CI=car.CI)

    sock = messaging.sub_sock("frogpilotCarState", timeout=1000)

    CS = car.read()
    CS.canValid = False
    car.CI.CS.fp_ret.pedalLost = True

    card.state_publish(CS)

    (message,) = messaging.drain_sock(sock, wait_for_one=True)

    assert message.frogpilotCarState.pedalLost


class TestGMDistanceMenu:
  @parameterized.expand([(CAR.CHEVROLET_BOLT_EUV, 3), (CAR.CHEVROLET_TRAILBLAZER, 3), (CAR.CHEVROLET_TRAX, 0)])
  def test_gap(self, candidate, gap):
    car = GMCar(candidate)
    car.set_signals("ASCMActiveCruiseControlStatus", ACCGapLevel=3)
    car.read()

    assert car.CI.CS.fp_ret.leadDistanceBars == gap


class TestPedalLost:
  def test_silent_messages(self):
    car = SimulatedCar(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True))

    # AEBCmd is the camera's, and counts as lost after a second
    for silent_messages, frames, lost in ((("GAS_SENSOR",), 40, True), ((), 10, False), (("AEBCmd",), 110, False), (("AEBCmd", "GAS_SENSOR"), 40, False)):
      for _ in range(frames):
        car.read(silent_messages=silent_messages)

      assert car.CI.CS.fp_ret.pedalLost == lost, silent_messages

  def test_stuck_counter(self):
    car = SimulatedCar(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True))
    car.pedal_counter = itertools.repeat(0)

    for _ in range(20):
      car.read()

    assert car.CI.CS.fp_ret.pedalLost
