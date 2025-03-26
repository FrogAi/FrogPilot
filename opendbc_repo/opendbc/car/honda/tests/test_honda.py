import unittest

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, gen_empty_fingerprint, structs
from opendbc.car.can_definitions import CanData
from opendbc.car.honda.hondacan import CanBus, create_acc_commands
from opendbc.car.honda.interface import CarInterface
from opendbc.car.honda.values import CAR, DBC, HondaFlags


class TestHondaFingerprint(unittest.TestCase):
  def test_tja_bosch_only(self):
    for car_model in CAR:
      if car_model.config.flags & HondaFlags.BOSCH_TJA_CONTROL:
        assert car_model.config.flags & HondaFlags.BOSCH, "Nidec car found with TJA control"


class TestHondaRadarlessBraking(unittest.TestCase):
  def _brake_assist(self, car, flags, accel, stopping_counter):
    CP = structs.CarParams(carFingerprint=car, flags=int(car.config.flags | flags), safetyConfigs=[structs.CarParams.SafetyConfig()])
    dbc = DBC[car][Bus.pt]
    commands = create_acc_commands(CANPacker(dbc), CanBus(CP), True, True, accel, 0, stopping_counter, CP)
    parser = CANParser(dbc, [("ACC_CONTROL", 0)], commands[0][2])
    parser.update([(1, commands)])
    return bool(parser.vl["ACC_CONTROL"]["COMPUTER_BRAKE_ASSIST"])

  def test_brake_assist(self):
    radarless = [car for car in CAR if car.config.flags & HondaFlags.BOSCH_RADARLESS]
    assert CAR.HONDA_CIVIC_2022 in radarless and CAR.ACURA_ADX in radarless

    for car in radarless:
      for flags in (HondaFlags(0), HondaFlags.HYBRID, HondaFlags.BOSCH_ALT_BRAKE):
        with self.subTest(car=car, flags=flags):
          while_braking = car == CAR.ACURA_ADX or (car == CAR.HONDA_CIVIC_2022 and flags == HondaFlags.HYBRID)
          assert self._brake_assist(car, flags, -2.0, 0) == while_braking
          assert self._brake_assist(car, flags, -2.0, 1) == while_braking
          assert not self._brake_assist(car, flags, 1.0, 0)
          assert self._brake_assist(car, flags, -2.0, 201)


class TestHondaCarState(unittest.TestCase):
  def test_set_speed_in_mph(self):
    # what the car sends for each mph it shows
    for car, kph_per_mile in ((CAR.HONDA_CIVIC, 1.6), (CAR.HONDA_CRV, 1.6), (CAR.HONDA_PILOT, 1.609344)):
      CI = CarInterface(CarInterface.get_params(car, gen_empty_fingerprint(), [], True, False, False))
      CI.update([])
      packer = CANPacker(DBC[car][Bus.pt])
      # 64, 69, and 90 mph are a mile off on the first two cars when a mile counts as 1.609 km
      for i, mph in enumerate((25, 64, 69, 90)):
        with self.subTest(car=car, mph=mph):
          sent = round(mph * kph_per_mile)
          msgs = [packer.make_can_msg("CAR_SPEED", 0, {"IMPERIAL_UNIT": 1}), packer.make_can_msg("CRUISE", 0, {"CRUISE_SPEED_PCM": sent})]
          CS = CI.update([(int(i * 1e8), [CanData(*msg) for msg in msgs])])
          self.assertAlmostEqual(CS.cruiseState.speed * 3.6, sent, places=4)
          self.assertEqual(round(CS.cruiseState.speedCluster / 0.44704), mph)

          CC = structs.CarControl(enabled=True, hudControl={"setSpeed": CS.cruiseState.speedCluster, "speedVisible": True}).as_reader()
          can_sends = []
          for _ in range(10):
            can_sends.extend(CI.apply(CC, 0)[1])
          parser = CANParser(DBC[car][Bus.pt], [("ACC_HUD", 0)], 0)
          parser.update([(1, can_sends)])
          self.assertEqual(parser.vl["ACC_HUD"]["CRUISE_SPEED"], sent)
