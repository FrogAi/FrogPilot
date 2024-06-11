import pytest

from cereal import car
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.ford.interface import CarInterface
from openpilot.selfdrive.car.ford.values import CAR
from openpilot.selfdrive.pandad import can_list_to_can_capnp

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar

GearShifter = car.CarState.GearShifter


def ford_car(candidate, automatic=True):
  fingerprint = gen_empty_fingerprint()

  if automatic:
    fingerprint[0][0x5A] = 8

  return SimulatedCar(CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=False))


# The frames are from a real 2018 Fusion
def read_frame(address, dat):
  CI = ford_car(CAR.FORD_FUSION_MK2).CI

  return CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([[address, 0, bytes.fromhex(dat), 0]])])


def sensors_invalid(CS):
  return car.CarEvent.EventName.vehicleSensorsInvalid in [event.name for event in CS.events]


class TestFordFusion:
  def test_can_valid(self):
    fusion = ford_car(CAR.FORD_FUSION_MK2)

    for _ in range(110):
      CS = fusion.read(silent_messages=("PowertrainData_10", "SteeringPinion_Data"))

    assert CS.canValid

  def test_gear(self):
    assert read_frame(0x230, "0002000000000000").gearShifter == GearShifter.reverse

  def test_manual_gear(self):
    fusion = ford_car(CAR.FORD_FUSION_MK2, automatic=False)
    fusion.set_signals("BCM_Lamp_Stat_FD1", RvrseLghtOn_B_Stat=1)

    for _ in range(30):
      CS = fusion.read(silent_messages=("TransGearData",))

    assert CS.canValid
    assert CS.gearShifter == GearShifter.reverse

  def test_other_ford(self):
    escape = ford_car(CAR.FORD_ESCAPE_MK4)
    escape.set_signals("PowertrainData_10", TrnRng_D_Rq=3)
    escape.set_signals("SteeringPinion_Data", StePinComp_An_Est=10., StePinCompAnEst_D_Qf=3)

    for _ in range(30):
      CS = escape.read(silent_messages=("ParkAid_Data", "TransGearData"))

    assert CS.canValid
    assert CS.gearShifter == GearShifter.drive
    assert not sensors_invalid(CS)
    assert CS.steeringAngleDeg == pytest.approx(10.)

  def test_steering_angle(self):
    CS = read_frame(0x3A8, "01003a1e00000000")

    assert not sensors_invalid(CS)
    assert CS.steeringAngleDeg == pytest.approx(487.8)

  def test_untrusted_steering_angle(self):
    fusion = ford_car(CAR.FORD_FUSION_MK2)

    for park_assist_state, steering_requested, angle in ((1, 0, 10.), (0, 1, 10.), (0, 0, 2276.6)):
      fusion.set_signals("ParkAid_Data", ApaSys_D_Stat=park_assist_state, EPASExtAngleStatReq=steering_requested, ExtSteeringAngleReq2=angle)

      assert sensors_invalid(fusion.read()), (park_assist_state, steering_requested, angle)
