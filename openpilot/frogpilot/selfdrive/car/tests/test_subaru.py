from types import SimpleNamespace

from opendbc.car import Bus, gen_empty_fingerprint, structs
from opendbc.car.subaru.interface import CarInterface
from opendbc.car.subaru.values import CAR, CanBus, CarControllerParams, SubaruSafetyFlags
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar

BRAKE_PEDAL_ADDRESS = 0x139
STEERING_TORQUE_ADDRESS = 0x119

RAISED_CARS = {
  CAR.SUBARU_IMPREZA: CAR.SUBARU_IMPREZA_MODIFIED,
  CAR.SUBARU_LEGACY: CAR.SUBARU_LEGACY_MODIFIED,
  CAR.SUBARU_OUTBACK: CAR.SUBARU_OUTBACK_MODIFIED,
}

SNG_OFF = SimpleNamespace(subaru_sng=False)
SNG_ON = SimpleNamespace(subaru_sng=True)


def brake_pedal(bus, counter, speed, rest):
  dat = bytes([0xA0 | counter, speed]) + rest

  return BRAKE_PEDAL_ADDRESS, bytes([(0x39 + 0x01 + sum(dat)) & 0xFF]) + dat, bus


def subaru_params(candidate, is_release=False):
  fingerprint = gen_empty_fingerprint()
  fingerprint[0][STEERING_TORQUE_ADDRESS] = 8

  return CarInterface.get_params(candidate, fingerprint, [], False, is_release, False)


class SubaruCar(SimulatedCar):
  def __init__(self):
    super().__init__(subaru_params(CAR.SUBARU_FORESTER))

  def copies(self, enabled=True, toggles=SNG_ON):
    CC = structs.CarControl(enabled=enabled)

    sends = self.CI.apply(CC.as_reader(), self.nanos, toggles)[1]

    return [message for message in sends if message[0] == BRAKE_PEDAL_ADDRESS]

  def step(self, car_follow=1, cruise_state=0, wheel_speed=0., **controls):
    self.set_signals("ES_DashStatus", Cruise_State=cruise_state)
    self.set_signals("ES_Distance", Car_Follow=car_follow)
    self.set_signals("Wheel_Speeds", RR=wheel_speed)
    self.read()

    return self.copies(**controls)

  def stop(self):
    for _ in range(51):
      copies = self.step()

    assert copies


class TestSubaruSNG(OpenpilotTestCase):
  def test_cars(self):
    release_cars = {CAR.SUBARU_FORESTER, CAR.SUBARU_IMPREZA_2020}

    for is_release, sng_cars in ((False, release_cars | {CAR.SUBARU_ASCENT, CAR.SUBARU_IMPREZA, CAR.SUBARU_IMPREZA_MODIFIED}), (True, release_cars)):
      for candidate in CAR:
        CI = CarInterface(subaru_params(candidate, is_release))
        CI.update([])

        has_flag = CI.CP.safetyConfigs[0].safetyParam & SubaruSafetyFlags.SNG != 0

        reads_message = BRAKE_PEDAL_ADDRESS in CI.can_parsers[Bus.pt].addresses

        assert has_flag == reads_message == (candidate in sng_cars), (candidate, is_release)

  def test_copy(self):
    car = SubaruCar()
    car.stop()

    # Two of the car's messages at once
    newest = bytes.fromhex("a05ec3963c")
    car.CI.update([(car.nanos, [brake_pedal(CanBus.main, 14, 0, bytes(5)), brake_pedal(CanBus.main, 15, 0, newest)])])

    assert car.copies() == [brake_pedal(CanBus.camera, 0, 53, newest)]

    car.read(silent_messages=("Brake_Pedal",))

    assert not car.copies()

  def test_interruptions(self):
    car = SubaruCar()
    car.stop()

    for interruption in (
      {"car_follow": 0},
      {"cruise_state": 1},
      {"cruise_state": 3},
      {"enabled": False},
      {"toggles": None},
      {"toggles": SNG_OFF},
    ):
      assert not car.step(**interruption), interruption
      assert car.step(), interruption

  def test_standstill_time(self):
    car = SubaruCar()

    # Engaging late doesn't start the wait over, and moving does
    for enabled in (True, False):
      assert not car.step(wheel_speed=0.057)

      assert not any(car.step(enabled=enabled) for _ in range(50)), enabled
      assert car.step(), enabled


class TestSubaruTorque(OpenpilotTestCase):
  def has_flag(self, CP):
    return CP.safetyConfigs[0].safetyParam & SubaruSafetyFlags.RAISED_TORQUE != 0

  def test_cars(self):
    for is_release in (False, True):
      for candidate in CAR:
        name = RAISED_CARS.get(candidate, candidate)

        CP = subaru_params(candidate, is_release)

        assert CP.carFingerprint == name, (candidate, is_release)
        assert self.has_flag(CP) == name.endswith("_MODIFIED"), (candidate, is_release)
        assert CP.to_dict() == subaru_params(name, is_release).to_dict(), (candidate, is_release)

  def test_empty_fingerprint(self):
    for candidate in CAR:
      CP = CarInterface.get_non_essential_params(candidate)

      assert CP.carFingerprint == candidate, candidate
      assert self.has_flag(CP) == candidate.endswith("_MODIFIED"), candidate

  def test_impreza_tune(self):
    torques = []
    for CP in (CarInterface.get_non_essential_params(CAR.SUBARU_IMPREZA), subaru_params(CAR.SUBARU_IMPREZA)):
      pid = CP.lateralTuning.pid
      torques.append([gain * CarControllerParams(CP).STEER_MAX for gain in (pid.kf, *pid.kiV, *pid.kpV)])

    for stock_torque, raised_torque in zip(*torques, strict=True):
      self.assertAlmostEqual(raised_torque, stock_torque, delta=0.001)

  @parameterized.expand([(CAR.SUBARU_IMPREZA, 3071), (CAR.SUBARU_OUTBACK, 1500)])
  def test_panda(self, candidate, most_torque):
    car = SimulatedCar(subaru_params(candidate))
    car.set_safety()
    car.set_signals("CruiseControl", Cruise_Activated=1)

    # The driver pushes against it harder and harder
    for driver_torque, torque in ((0, most_torque), (80, most_torque - 1000), (200, 0)):
      car.set_signals("Steering_Torque", Steer_Torque_Sensor=-driver_torque)

      for _ in range(130):
        car.read()
        car.receive()

        assert not car.blocked(car.control(torque=1.)), driver_torque

      assert car.actuators_output.torqueOutputCan == torque, driver_torque
