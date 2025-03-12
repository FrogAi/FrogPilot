import pytest

from panda import Panda
from parameterized import parameterized

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.gm.carcontroller import CarController
from openpilot.selfdrive.car.gm.carstate import CarState
from openpilot.selfdrive.car.gm.fingerprints import FINGERPRINTS
from openpilot.selfdrive.car.gm.interface import CarInterface
from openpilot.selfdrive.car.gm.radar_interface import RADAR_HEADER_MSG
from openpilot.selfdrive.car.gm.values import CAMERA_ACC_CAR, CAR, DBC, GM_RX_OFFSET, CanBus, GMSafetyFlags
from openpilot.selfdrive.pandad import can_list_to_can_capnp

CAMERA_DIAGNOSTIC_ADDRESS = 0x24b


def drive_volt(direction):
  fingerprint = gen_empty_fingerprint()
  fingerprint[CanBus.OBSTACLE][RADAR_HEADER_MSG] = 7

  CP = CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], experimental_long=False, docs=False)
  CI = CarInterface(CP, CarController, CarState)
  packer = CANPacker(DBC[CP.carFingerprint]["pt"])

  CC = car.CarControl.new_message()
  can = [packer.make_can_msg("EBCMWheelSpdFront", CanBus.POWERTRAIN, {"FLWheelSpd": 18, "FRWheelSpd": 18}),
         packer.make_can_msg("EBCMWheelSpdRear", CanBus.POWERTRAIN, {"RLWheelDir": direction, "RLWheelSpd": 18, "RRWheelDir": direction, "RRWheelSpd": 18})]
  CS = CI.update(CC, [can_list_to_can_capnp(can)])

  return CS, CI.apply(CC.as_reader(), 0)[1]


class TestGMFingerprint:
  @parameterized.expand(FINGERPRINTS.items())
  def test_can_fingerprints(self, car_model, fingerprints):
    assert len(fingerprints) > 0

    assert all(len(finger) for finger in fingerprints)

    # The camera can sometimes be communicating on startup
    if car_model in CAMERA_ACC_CAR:
      for finger in fingerprints:
        for required_addr in (CAMERA_DIAGNOSTIC_ADDRESS, CAMERA_DIAGNOSTIC_ADDRESS + GM_RX_OFFSET):
          assert finger.get(required_addr) == 8, required_addr


class TestGMRollingBack:
  def test_car_state(self):
    CS, _ = drive_volt(direction=2)

    assert not CS.standstill
    assert CS.vEgo == pytest.approx(-5., abs=0.02)

  def test_commands(self):
    _, forward = drive_volt(direction=1)
    _, backward = drive_volt(direction=2)

    assert backward == forward


class TestGMVolt2019:
  def test_regen_paddle(self):
    CP = CarInterface.get_params(CAR.CHEVROLET_VOLT_2019, gen_empty_fingerprint(), [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    can = [packer.make_can_msg("EBCMRegenPaddle", CanBus.POWERTRAIN, {"RegenPaddle": 2})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CP.safetyConfigs[0].safetyParam == GMSafetyFlags.EV.value | Panda.FLAG_GM_HW_CAM
    assert CS.regenBraking
