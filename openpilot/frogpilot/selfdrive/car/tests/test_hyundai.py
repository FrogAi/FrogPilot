import openpilot.cereal.messaging as messaging

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint, structs
from opendbc.car.hyundai.carcontroller import CarController
from opendbc.car.hyundai.interface import CarInterface
from opendbc.car.hyundai.radar_interface import RADAR_START_ADDR
from opendbc.car.hyundai.values import CAR, DBC, MODIFIED_CARS, STOCK_CARS, TACO_TORQUE_HACK_CARS, CarControllerParams, HyundaiFlags, HyundaiSafetyFlags
from openpilot.common.parameterized import parameterized
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar


class HyundaiCanfdCar(SimulatedCar):
  def __init__(self, candidate, taco_torque_hack=False):
    CP = CarInterface.get_non_essential_params(candidate)

    if taco_torque_hack:
      CP.safetyConfigs[-1].safetyParam |= HyundaiSafetyFlags.CANFD_TACO_TORQUE_HACK.value

    super().__init__(CP)

    self.set_signals("SCC_CONTROL", ACCMode=1)

    self.set_safety()
    self.safety.set_controls_allowed(True)

  def set_speed(self, speed_kph):
    self.set_signals("WHEEL_SPEEDS", **{f"WHL_Spd{wheel}Val": speed_kph for wheel in ("FL", "FR", "RL", "RR")})

  def steer(self, wheel_speed, torque, driver_torque=0):
    self.set_signals("MDPS", MDPS_StrTqSnsrVal=driver_torque)
    self.set_speed(wheel_speed * 0.03125)
    self.read()
    self.receive()

    blocked = self.blocked(self.control(torque=torque))
    assert not blocked, (wheel_speed, blocked)

    return self.actuators_output.torqueOutputCan


class TestHyundaiAzeraDiesel(OpenpilotTestCase):
  def test_car_params(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][RADAR_START_ADDR] = 8

    for is_release in (False, True):
      CP = CarInterface.get_params(CAR.HYUNDAI_AZERA_DIESEL_6TH_GEN, fingerprint, [], True, is_release, False)

      assert CP.dashcamOnly == is_release
      assert CP.openpilotLongitudinalControl
      assert not CP.radarUnavailable

  def test_gear(self):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.HYUNDAI_AZERA_DIESEL_6TH_GEN))
    CI.update([])

    packer = CANPacker(DBC[CI.CP.carFingerprint][Bus.pt])

    CS = CI.update([(1, [packer.make_can_msg("CLU15", 0, {"CF_Clu_Gear": 8})])])

    assert CS.gearShifter == structs.CarState.GearShifter.drive


class TestHyundaiSmartMDPS(OpenpilotTestCase):
  def get_params(self, candidate, is_release=False, smart_mdps=True):
    fingerprint = gen_empty_fingerprint()

    if smart_mdps:
      fingerprint[0][0x2AA] = 4

    return CarInterface.get_params(candidate, fingerprint, [], False, is_release, False)

  def steer(self, CP):
    CI = CarInterface(CP)
    CI.update([])

    CC = structs.CarControl(enabled=True, latActive=True)

    return CI.apply(CC.as_reader(), 0)[1]

  @parameterized.expand([CAR.HYUNDAI_ELANTRA, CAR.HYUNDAI_ELANTRA_MODIFIED])
  def test_car_params(self, candidate):
    stock_CP = self.get_params(candidate, smart_mdps=False)

    for is_release, min_steer_speed in ((False, 0.), (True, stock_CP.minSteerSpeed)):
      CP = self.get_params(candidate, is_release)

      assert CP.carFingerprint == CAR.HYUNDAI_ELANTRA_MODIFIED
      assert CP.minSteerSpeed == min_steer_speed, is_release

  def test_minimum_speed_cars(self):
    minimum_speed_cars = {car for car in CAR if not car.config.flags & HyundaiFlags.CANFD and car.config.specs.minSteerSpeed > 0.}

    assert set(MODIFIED_CARS) == minimum_speed_cars - set(STOCK_CARS)

  @parameterized.expand([CAR.HYUNDAI_SONATA, CAR.KIA_EV6])
  def test_other_car(self, candidate):
    assert self.get_params(candidate).carFingerprint == candidate

  # What the car's name decides after CarParams
  @parameterized.expand(MODIFIED_CARS)
  def test_steering(self, candidate):
    CP = self.get_params(candidate)
    stock_CP = self.get_params(candidate, smart_mdps=False)

    assert vars(CarControllerParams(CP)) == vars(CarControllerParams(stock_CP))
    assert self.steer(CP) == self.steer(stock_CP)


class TestHyundaiTacoTorqueHack(OpenpilotTestCase):
  def test_card(self):
    params = Params()
    params.put_bool("OpenpilotEnabledToggle", True, block=True)
    params.put_bool("TuningLevelConfirmed", True, block=True)

    for candidate, saved, tuning_level, name, shown in (
      (CAR.KIA_EV6, True, "ADVANCED", CAR.KIA_EV6_MODIFIED, True),
      (CAR.HYUNDAI_TUCSON_4TH_GEN_US, True, "ADVANCED", CAR.HYUNDAI_TUCSON_4TH_GEN_US, False),
      (CAR.KIA_EV6, True, "STANDARD", CAR.KIA_EV6, False),
      (CAR.KIA_SORENTO_2024, True, "ADVANCED", CAR.KIA_SORENTO_2024, False),
      (CAR.KIA_EV6, False, "ADVANCED", CAR.KIA_EV6, True),
    ):
      params.put("TuningLevel", frogpilot_variables.TUNING_LEVELS[tuning_level], block=True)
      params.put_bool("TacoTorqueHack", saved, block=True)

      CP = CarInterface.get_non_essential_params(candidate)

      card = Car(CI=CarInterface(CP), RI=CarInterface.RadarInterface(CP))

      case = (candidate, saved, tuning_level)

      saved_CP = messaging.log_from_bytes(params.get("CarParams"), structs.CarParams)

      has_bit = saved_CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.CANFD_TACO_TORQUE_HACK != 0

      assert saved_CP.carFingerprint == name, case
      assert has_bit == (name != candidate), case
      assert isinstance(card.CI.CC, CarController) and card.CI.CC.params.TACO_TORQUE_HACK == has_bit, case
      assert frogpilot_variables.FrogPilotSettings(params).applies("TacoTorqueHack") == shown, case

  def test_limits(self):
    for candidate, taco_torque_hack, wheel_speed, allowance, frames, max_torque, fall in (
      (CAR.KIA_EV6_MODIFIED, False, 1267, 250, 135, 270, 3),
      (CAR.KIA_EV6, True, 1267, 350, 39, 384, 10),
      (CAR.KIA_EV6, True, 1268, 350, 165, 330, 3),
    ):
      case = (taco_torque_hack, wheel_speed)

      ev6 = HyundaiCanfdCar(candidate, taco_torque_hack)

      for _ in range(frames):
        torque = ev6.steer(wheel_speed, 1., driver_torque=-allowance)

      assert torque == max_torque, case
      assert ev6.actuators_output.torque == 1., case
      assert not ev6.CI.CS.out.steeringPressed, case

      for _ in range(6):
        torque = ev6.steer(wheel_speed, 1., driver_torque=-allowance - 1)

      assert torque == max_torque - 2, case
      assert ev6.CI.CS.out.steeringPressed, case
      assert ev6.steer(wheel_speed, 0.) == max_torque - 2 - fall, case

  def test_names(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x50] = 16

    for stock, modified in TACO_TORQUE_HACK_CARS.items():
      results = []
      for candidate in (stock, modified):
        lka_CP = CarInterface.get_params(candidate, fingerprint, [], False, False, False)
        lka_CP.carFingerprint = stock

        canfd_car = HyundaiCanfdCar(candidate)
        canfd_car.set_signals("BLINKERS", LEFT_LAMP=1, RIGHT_LAMP_ALT=1)

        torque = canfd_car.steer(0, 1.)
        canfd_car.CP.carFingerprint = stock

        results.append((canfd_car.CI.CS.out.to_dict(), canfd_car.CP.to_dict(), lka_CP.to_dict(), torque))

      assert results[0] == results[1], stock

  def test_speed_changes(self):
    for direction in (-1, 1):
      ev6 = HyundaiCanfdCar(CAR.KIA_EV6, taco_torque_hack=True)

      for _ in range(39):
        ev6.steer(1152, direction)

      # 10 to 14 m/s and back, at 5 m/s^2
      for wheel_speed in (*range(1152, 1613, 6), *range(1612, 1151, -6)):
        torque = ev6.steer(wheel_speed, direction)

        if wheel_speed >= 1268:
          assert abs(torque) <= 330, (direction, wheel_speed)

      assert torque == direction * 384, direction

  def test_wheel_spin(self):
    for wheel in ("FL", "RR"):
      ev6 = HyundaiCanfdCar(CAR.KIA_EV6, taco_torque_hack=True)

      for _ in range(39):
        ev6.steer(1100, 1.)

      # 9.5 m/s with one wheel at 14, so 10.7 on average
      ev6.set_signals("WHEEL_SPEEDS", **{f"WHL_Spd{wheel}Val": 1612 * 0.03125})

      blocked = []
      for _ in range(100):
        ev6.read()
        ev6.receive()

        blocked += ev6.blocked(ev6.control(torque=1.))

      assert ev6.actuators_output.torqueOutputCan == 384, wheel
      assert not blocked, (wheel, len(blocked))
