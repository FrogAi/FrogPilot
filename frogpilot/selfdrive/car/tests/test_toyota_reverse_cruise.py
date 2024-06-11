from types import SimpleNamespace

from cereal import car
from openpilot.selfdrive.car.toyota.carcontroller import CarController
from openpilot.selfdrive.car.toyota.carstate import CarState
from openpilot.selfdrive.car.toyota.interface import CarInterface
from openpilot.selfdrive.car.toyota.values import CAR

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.frogpilot.selfdrive.car.tests.test_toyota_pedal import ACC_CONTROL_ADDRESS
from openpilot.opgm.selfdrive.car.tests.test_gm import sent_to

OFF = SimpleNamespace(lock_doors=False, reverse_cruise_increase=False, unlock_doors=False)
ON = SimpleNamespace(lock_doors=False, reverse_cruise_increase=True, unlock_doors=False)

# Each step is its frames, whether cruise is on, the + and - buttons, and the set speed on the dash
HOLD = [(55, 1, 1, 0, 65), (45, 1, 1, 0, 66), (20, 1, 0, 0, 66)]
HOLD_BY_5 = [(55, 1, 1, 0, 60), (45, 1, 1, 0, 65), (20, 1, 0, 0, 65)]
TAP = [(30, 1, 0, 0, 60), (20, 1, 1, 0, 60), (30, 1, 1, 0, 65), (30, 1, 0, 0, 65)]


class ToyotaCruiseCar(SimulatedCar):
  def __init__(self):
    super().__init__(CarInterface.get_non_essential_params(CAR.TOYOTA_COROLLA_TSS2))

  def drive(self, steps, frogpilot_toggles=ON):
    start_frame = self.CI.CC.frame

    sent = []
    for frames, cruise_on, plus, minus, set_speed in steps:
      self.set_signals("CLUTCH", RES_BTN=plus, SET_BTN=minus)
      self.set_signals("PCM_CRUISE", CRUISE_ACTIVE=cruise_on)
      self.set_signals("PCM_CRUISE_SM", UI_SET_SPEED=set_speed)

      sent += self.run(frames, frogpilot_toggles=frogpilot_toggles)

    return {message[0] - start_frame: self.decode(message)["ALLOW_LONG_PRESS"] for message in sent_to(sent, ACC_CONTROL_ADDRESS)}


class TestToyotaReverseCruise:
  def test_cancel(self):
    CC = car.CarControl.new_message(cruiseControl={"cancel": True})

    toyota_car = SimulatedCar(CarInterface.get_non_essential_params(CAR.TOYOTA_COROLLA))

    can_sends = toyota_car.CI.apply(CC.as_reader(), 0, ON)[1]

    (command,) = sent_to([(0, address, dat, bus) for address, _, dat, bus in can_sends], ACC_CONTROL_ADDRESS)

    assert toyota_car.decode(command)["ALLOW_LONG_PRESS"] == 1

  # A hold is only sent 3 once an earlier press has shown that the car takes a 2
  def test_car_listens(self):
    for case, steps, listens in (
      ("cruise just on", [(30, 0, 0, 0, 60), (3, 1, 0, 0, 60), (20, 1, 1, 0, 60), (30, 1, 1, 0, 65)], False),
      ("hold by 5", HOLD_BY_5, False),
      ("other button's hold by 5", [*HOLD_BY_5[:2], (10, 1, 1, 1, 65), (40, 1, 0, 1, 70)], False),
      ("tap by -5", [(20, 1, 0, 1, 70), (30, 1, 0, 1, 65)], True),
      ("tap by 1", [(20, 1, 1, 0, 64), (30, 1, 1, 0, 65)], False),
      ("tap by 1, then hold by 5", [(20, 1, 1, 0, 59), (40, 1, 1, 0, 60), (40, 1, 1, 0, 65)], False),
      ("tap by 2", [(20, 1, 1, 0, 63), (30, 1, 1, 0, 65)], True),
    ):
      toyota_car = ToyotaCruiseCar()

      sent = toyota_car.drive([(30, 1, 0, 0, steps[0][-1]), *steps, (30, 1, 0, 0, 65)])

      assert set(sent.values()) == {2}, case
      assert (3 in toyota_car.drive(HOLD).values()) == listens, case

  def test_hold(self):
    for case, steps, held_frames in (
      ("cruise just on", [(30, 0, 0, 0, 65), (19, 1, 0, 0, 65), *HOLD], range(0)),
      ("cruise on before", [(30, 0, 0, 0, 65), (20, 1, 0, 0, 65), *HOLD], range(90, 150)),
      ("hold after the other button's tap", [(20, 1, 1, 0, 65), (10, 1, 1, 0, 70), (20, 1, 1, 1, 70), (50, 1, 0, 1, 70), (20, 1, 0, 0, 70)], range(70, 100)),
      ("slow tap", [(41, 1, 1, 0, 65), (19, 1, 1, 0, 70), (20, 1, 0, 0, 70)], range(40, 60)),
      ("tap", [(40, 1, 1, 0, 65), (20, 1, 1, 0, 70), (20, 1, 0, 0, 70)], range(0)),
      ("taps in a row", [(20, 1, 0, 1, 65), (30, 1, 0, 1, 60), (30, 1, 0, 1, 55), (50, 1, 0, 1, 50), (20, 1, 0, 0, 50)], range(0)),
    ):
      toyota_car = ToyotaCruiseCar()
      toyota_car.drive(TAP)

      for frame, allow_long_press in toyota_car.drive(steps).items():
        assert (allow_long_press == 3) == (frame in held_frames), (case, frame)
        assert allow_long_press in (2, 3), (case, frame)

  def test_missing_buttons(self):
    toyota_car = ToyotaCruiseCar()
    toyota_car.CI = CarInterface(toyota_car.CP, CarController, CarState)

    for _ in range(10):
      CS = toyota_car.read(silent_messages=("CLUTCH",))

    assert CS.canValid

  def test_switching(self):
    toyota_car = ToyotaCruiseCar()

    for frogpilot_toggles in (None, OFF):
      assert set(toyota_car.drive(TAP + HOLD, frogpilot_toggles).values()) == {1}, frogpilot_toggles

    assert set(toyota_car.drive([(30, 1, 0, 0, 65), *HOLD]).values()) == {2}

    toyota_car.drive(TAP)

    assert set(toyota_car.drive(HOLD, OFF).values()) == {1}
