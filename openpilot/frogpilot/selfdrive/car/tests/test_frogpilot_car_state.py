import openpilot.cereal.messaging as messaging

from opendbc.car.gm.radar_interface import RadarInterface
from opendbc.car.gm.values import CAR
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import GMCar
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params


class TestFrogPilotCarState(OpenpilotTestCase):
  # A lost pedal is only told apart while the car's CAN is invalid
  def test_sent_with_invalid_can(self):
    car = GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True)

    card = Car(CI=car.CI, RI=RadarInterface(car.CP))

    sock = messaging.sub_sock("frogpilotCarState", timeout=1000)

    CS = car.read()
    CS.canValid = False
    car.CI.CS.fp_ret.pedalLost = True

    card.state_publish(CS, None)

    (message,) = messaging.drain_sock(sock, wait_for_one=True)

    assert message.frogpilotCarState.pedalLost


class TestGMDistanceMenu(OpenpilotTestCase):
  @parameterized.expand([(CAR.CHEVROLET_BOLT_EUV, 3), (CAR.CHEVROLET_TRAILBLAZER, 3), (CAR.CHEVROLET_TRAX, 0)])
  def test_gap(self, candidate, gap):
    car = GMCar(candidate)
    car.set_signals("ASCMActiveCruiseControlStatus", ACCGapLevel=3)
    car.read()

    assert car.CI.CS.fp_ret.leadDistanceBars == gap


class TestPedalLost(OpenpilotTestCase):
  def test_silent_messages(self):
    car = SimulatedCar(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True))

    # A message's rate is learned over its first second, and AEBCmd is the camera's
    for silent_messages, frames, lost in (((), 110, False), (("GAS_SENSOR",), 40, True), ((), 10, False), (("AEBCmd", "GAS_SENSOR"), 40, False)):
      for _ in range(frames):
        car.read(silent_messages)

      assert car.CI.CS.fp_ret.pedalLost == lost, silent_messages

  def test_stuck_counter(self):
    car = SimulatedCar(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True))
    car.set_signals("GAS_SENSOR", COUNTER_PEDAL=0)

    for _ in range(10):
      car.read()

    assert car.CI.CS.fp_ret.pedalLost
