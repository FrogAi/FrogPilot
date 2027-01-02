from types import SimpleNamespace

from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR, ToyotaFlags
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import sent_to

DIAGNOSTIC_ADDRESS = 0x750

LOCK = (DIAGNOSTIC_ADDRESS, bytes.fromhex("4005301100800000"), 0)
UNLOCK = (DIAGNOSTIC_ADDRESS, bytes.fromhex("4005301100400000"), 0)

BOTH = SimpleNamespace(lock_doors=True, reverse_cruise_increase=False, unlock_doors=True)
LOCK_ONLY = SimpleNamespace(lock_doors=True, reverse_cruise_increase=False, unlock_doors=False)
UNLOCK_ONLY = SimpleNamespace(lock_doors=False, reverse_cruise_increase=False, unlock_doors=True)

GEARS = {
  "D": 0,
  "N": 8,
  "P": 32,
  "R": 16,
  "unknown": 2,
}


class TestToyotaDoorLocks(OpenpilotTestCase):
  def test_radar_off(self):
    CP = CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_TSS2_2022)
    CP.flags |= ToyotaFlags.DISABLE_RADAR.value

    car = SimulatedCar(CP)

    sent = car.run(100, frogpilot_toggles=BOTH)

    assert [message[0] for message in sent_to(sent, DIAGNOSTIC_ADDRESS)] == [0, 15, 20, 40, 60, 80]

  # Each step is one look at the gear, and a message goes out at the 16th of its 20 frames
  def test_shifts(self):
    for case, steps, expected in (
      ("lock off", [("P", UNLOCK_ONLY), ("D", UNLOCK_ONLY), ("D", BOTH), ("P", BOTH)], [(75, *UNLOCK)]),
      ("no settings yet", [("D", None), ("D", BOTH)], [(35, *LOCK)]),
      ("shifts", [("P", BOTH), ("R", BOTH), ("N", BOTH), ("D", BOTH), ("P", BOTH), ("P", BOTH), ("D", BOTH)], [(35, *LOCK), (95, *UNLOCK), (135, *LOCK)]),
      ("starts in drive", [("D", BOTH), ("D", BOTH)], [(15, *LOCK)]),
      ("unknown in drive", [("D", BOTH), ("unknown", BOTH), ("D", BOTH)], [(15, *LOCK)]),
      ("unknown in park", [("P", BOTH), ("unknown", BOTH), ("P", BOTH), ("unknown", BOTH), ("D", BOTH)], [(95, *LOCK)]),
      ("unlock off", [("P", LOCK_ONLY), ("D", LOCK_ONLY), ("P", LOCK_ONLY), ("P", BOTH), ("D", BOTH)], [(35, *LOCK), (95, *LOCK)]),
    ):
      car = SimulatedCar(CarInterface.get_non_essential_params(CAR.TOYOTA_COROLLA_TSS2))

      sent = []
      for gear, frogpilot_toggles in steps:
        car.set_signals("GEAR_PACKET", GEAR=GEARS[gear])

        sent += car.run(20, frogpilot_toggles=frogpilot_toggles)

      assert sent_to(sent, DIAGNOSTIC_ADDRESS) == expected, case
