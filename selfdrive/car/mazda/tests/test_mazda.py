from parameterized import parameterized

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car.mazda.carcontroller import CarController
from openpilot.selfdrive.car.mazda.carstate import CarState
from openpilot.selfdrive.car.mazda.interface import CarInterface
from openpilot.selfdrive.car.mazda.values import CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp


class TestMazdaLaneLines:
  # CAM_LANEINFO from the stock camera on a CX-5 2022
  WAITING = bytes.fromhex("4201000000001040")
  STEERING = bytes.fromhex("4102000000001040")

  @parameterized.expand([(False, False, WAITING), (True, True, WAITING), (True, False, STEERING)])
  def test_lane_lines(self, lat_active, blocked, expected):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.MAZDA_CX5_2022), CarController, CarState)
    packer = CANPacker(DBC[CAR.MAZDA_CX5_2022]["pt"])
    can = [packer.make_can_msg("STEER_RATE", 0, {"LKAS_BLOCK": blocked}), (0x440, 0, self.WAITING, 2)]
    CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    _, can_sends = CI.apply(car.CarControl.new_message(latActive=lat_active).as_reader(), 0)

    assert [0x440, 0, expected, 0] in can_sends


class TestMazdaStopBlock:
  @parameterized.expand([
    # a stop's block, which ends 3.2 seconds after moving off at the latest, then one that begins while moving
    (CAR.MAZDA_CX5_2022, [(0, True, 600, 0, 0), (10, True, 320, 0, 0), (10, False, 5, 0, 50), (10, True, 5, 5, 0), (0, True, 5, 5, 0)]),
    # a second stop starts the 5 seconds over, then the block never clears
    (CAR.MAZDA_CX5_2022, [(0, True, 100, 0, 0), (10, True, 499, 0, 0), (0, True, 100, 0, 0), (10, True, 600, 101, 0)]),
    (CAR.MAZDA_CX9_2021, [(60, False, 5, 0, 50), (60, True, 5, 5, 100)]),
  ])
  def test_fault(self, candidate, steps):
    """Each step is a speed in km/h, whether the car blocks steering, and for how many frames, then how many of them are a fault and the last torque"""
    CI = CarInterface(CarInterface.get_non_essential_params(candidate), CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])
    CC = car.CarControl.new_message(latActive=True, actuators={"steer": 1.0}).as_reader()

    for speed, blocked, frames, faults, torque in steps:
      can = [packer.make_can_msg("ENGINE_DATA", 0, {"SPEED": speed}), packer.make_can_msg("STEER_RATE", 0, {"LKAS_BLOCK": blocked})]

      sent = []
      for _ in range(frames):
        fault = CI.update(CC, [can_list_to_can_capnp(can)]).steerFaultTemporary
        sent.append((fault, CI.apply(CC, 0)[0].steerOutputCan))

      assert (sum(fault for fault, _ in sent), sent[-1][1]) == (faults, torque), (speed, blocked)
