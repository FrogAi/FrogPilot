import pytest

from parameterized import parameterized
from types import SimpleNamespace

from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.subaru.interface import CarInterface
from openpilot.selfdrive.car.subaru.values import CAR, CanBus, CarControllerParams, SubaruFlags
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda import Panda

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

  return [BRAKE_PEDAL_ADDRESS, 0, bytes([(0x39 + 0x01 + sum(dat)) & 0xFF]) + dat, bus]


def subaru_params(candidate, experimental_long=False):
  fingerprint = gen_empty_fingerprint()
  fingerprint[0][STEERING_TORQUE_ADDRESS] = 8

  return CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=experimental_long)


class SubaruCar(SimulatedCar):
  def __init__(self):
    super().__init__(subaru_params(CAR.SUBARU_FORESTER))

  def copies(self, enabled=True, toggles=SNG_ON):
    CC = car.CarControl.new_message(enabled=enabled)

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


class TestSubaruSNG:
  def test_cars(self):
    release_cars = {CAR.SUBARU_FORESTER, CAR.SUBARU_IMPREZA_2020}

    for experimental_long, is_release, sng_cars in ((False, False, release_cars | {CAR.SUBARU_ASCENT, CAR.SUBARU_IMPREZA, CAR.SUBARU_IMPREZA_MODIFIED}),
                                                    (False, True, release_cars), (True, False, set())):
      Params().put_bool("IsReleaseBranch", is_release)

      for candidate in CAR:
        CP = subaru_params(candidate, experimental_long)

        has_flag = CP.flags & SubaruFlags.SNG != 0
        has_safety_flag = CP.safetyConfigs[0].safetyParam & Panda.FLAG_SUBARU_SNG != 0

        assert has_flag == has_safety_flag == (candidate in sng_cars), (candidate, experimental_long, is_release)

  def test_copy(self):
    subaru_car = SubaruCar()
    subaru_car.stop()

    # Two of the car's messages at once
    newest = bytes.fromhex("a05ec3963c")
    can = can_list_to_can_capnp([brake_pedal(CanBus.main, 14, 0, bytes(5)), brake_pedal(CanBus.main, 15, 0, newest)])
    subaru_car.CI.update(car.CarControl.new_message(), [can])

    assert subaru_car.copies() == [brake_pedal(CanBus.camera, 0, 53, newest)]

    subaru_car.read(silent_messages=("Brake_Pedal",))

    assert not subaru_car.copies()

  def test_interruptions(self):
    subaru_car = SubaruCar()
    subaru_car.stop()

    for interruption in (
      {"car_follow": 0},
      {"cruise_state": 1},
      {"cruise_state": 3},
      {"enabled": False},
      {"toggles": None},
      {"toggles": SNG_OFF},
    ):
      assert not subaru_car.step(**interruption), interruption
      assert subaru_car.step(), interruption

  def test_standstill_time(self):
    subaru_car = SubaruCar()

    # Engaging late doesn't start the wait over, and moving does
    for enabled in (True, False):
      assert not subaru_car.step(wheel_speed=0.057)

      assert not any(subaru_car.step(enabled=enabled) for _ in range(50)), enabled
      assert subaru_car.step(), enabled


class TestSubaruTorque:
  def has_flag(self, CP):
    return CP.safetyConfigs[0].safetyParam & Panda.FLAG_SUBARU_RAISED_TORQUE != 0

  def test_cars(self):
    for is_release in (False, True):
      Params().put_bool("IsReleaseBranch", is_release)

      for candidate in CAR:
        name = RAISED_CARS.get(candidate, candidate)

        CP = subaru_params(candidate)

        assert CP.carFingerprint == name, (candidate, is_release)
        assert self.has_flag(CP) == name.endswith("_MODIFIED"), (candidate, is_release)
        assert CP.to_dict() == subaru_params(name).to_dict(), (candidate, is_release)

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

    assert torques[1] == pytest.approx(torques[0], abs=0.001)

  @parameterized.expand([(CAR.SUBARU_IMPREZA, 3071), (CAR.SUBARU_OUTBACK, 1500)])
  def test_panda(self, candidate, most_torque):
    subaru_car = SimulatedCar(subaru_params(candidate))
    subaru_car.set_safety()
    subaru_car.set_signals("CruiseControl", Cruise_Activated=1)

    # The driver pushes against it harder and harder
    for driver_torque, torque in ((0, most_torque), (80, most_torque - 1000), (200, 0)):
      subaru_car.set_signals("Steering_Torque", Steer_Torque_Sensor=-driver_torque)

      for _ in range(130):
        subaru_car.read()
        subaru_car.receive()

        assert not subaru_car.blocked(subaru_car.control(steer=1.)), driver_torque

      assert subaru_car.actuators_output.steerOutputCan == torque, driver_torque
