import unittest

from opendbc.can import CANPacker
from opendbc.car import Bus, structs
from opendbc.car.can_definitions import CanData
from opendbc.car.mazda.interface import CarInterface
from opendbc.car.mazda.values import CAR, DBC, CarControllerParams


class TestMazdaLaneLines(unittest.TestCase):
  # CAM_LANEINFO from the stock camera on a CX-5 2022
  WAITING = bytes.fromhex("4201000000001040")
  STEERING = bytes.fromhex("4102000000001040")

  def test_lane_lines(self):
    for lat_active, blocked, expected in ((False, False, self.WAITING), (True, True, self.WAITING), (True, False, self.STEERING)):
      with self.subTest(lat_active=lat_active, blocked=blocked):
        CI = CarInterface(CarInterface.get_non_essential_params(CAR.MAZDA_CX5_2022))
        packer = CANPacker(DBC[CAR.MAZDA_CX5_2022][Bus.pt])
        CI.update([])
        CI.update([(0, [packer.make_can_msg("STEER_RATE", 0, {"LKAS_BLOCK": blocked}), CanData(0x440, self.WAITING, 2)])])

        _, can_sends = CI.apply(structs.CarControl(enabled=True, latActive=lat_active).as_reader(), 0)
        assert (0x440, expected, 0) in can_sends


class TestMazdaStopBlock(unittest.TestCase):
  def setUp(self):
    self.CI = CarInterface(CarInterface.get_non_essential_params(CAR.MAZDA_CX5_2022))
    self.packer = CANPacker(DBC[CAR.MAZDA_CX5_2022][Bus.pt])
    self.CI.update([])

  def _drive(self, speed, blocked, frames):
    """Returns each frame's fault and the torque sent, with openpilot asking for full steering"""
    CC = structs.CarControl(enabled=True, latActive=True, actuators={"torque": 1.0}).as_reader()

    faults, torques = [], []
    for _ in range(frames):
      CS = self.CI.update([(0, [self.packer.make_can_msg("ENGINE_DATA", 0, {"SPEED": speed}),
                                self.packer.make_can_msg("STEER_RATE", 0, {"LKAS_BLOCK": blocked})])])
      faults.append(CS.steerFaultTemporary)
      torques.append(self.CI.apply(CC, 0)[0].torqueOutputCan)
    return faults, torques

  def test_stop(self):
    self._drive(30, False, 100)
    self._drive(0, False, 1)

    # the block lasts as long as the stop, and up to 3.2 seconds more
    stop_faults, stop_torques = self._drive(0, True, 600)
    faults, torques = self._drive(10, True, 320)
    assert not any(stop_faults + faults)
    assert not any(stop_torques + torques)

    # steering builds up from zero at the usual rate
    faults, torques = self._drive(10, False, 5)
    assert not any(faults)
    assert torques == [CarControllerParams.STEER_DELTA_UP * i for i in range(1, 6)]

  def test_second_stop(self):
    self._drive(0, True, 100)
    self._drive(10, True, 499)

    # the EPS starts over at a stop, so the wait does too
    assert not any(self._drive(0, True, 100)[0])
    assert self._drive(10, True, 600)[0].index(True) == 499

  def test_block_never_clears(self):
    self._drive(0, True, 100)

    faults, torques = self._drive(10, True, 600)
    assert faults.index(True) == 499
    assert all(faults[499:])
    assert not any(torques)

    # another stop doesn't hide it
    assert all(self._drive(0, True, 100)[0])

  def test_block_while_moving(self):
    # right after a stop's block ends
    self._drive(0, True, 100)
    self._drive(10, True, 310)
    self._drive(10, False, 10)

    faults, torques = self._drive(10, True, 10)
    assert all(faults)
    assert not any(torques)

    # a stop doesn't hide it
    assert all(self._drive(0, True, 100)[0])

  def test_minimum_steering_speed(self):
    self.CI = CarInterface(CarInterface.get_non_essential_params(CAR.MAZDA_CX9_2021))
    self.CI.update([])

    # with one, openpilot keeps asking while the EPS blocks
    assert all(self._drive(50, True, 10)[1])


if __name__ == "__main__":
  unittest.main()
