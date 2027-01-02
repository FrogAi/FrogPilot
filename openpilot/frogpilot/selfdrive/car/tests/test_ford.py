from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.ford.interface import CarInterface
from opendbc.car.ford.values import CAR
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar

GearShifter = structs.CarState.GearShifter


def ford_car(candidate, automatic=True):
  fingerprint = gen_empty_fingerprint()

  if automatic:
    fingerprint[0][0x5A] = 8

  return SimulatedCar(CarInterface.get_params(candidate, fingerprint, [], False, False, False))


# The frames are from a real 2018 Fusion
def read_frame(address, dat):
  car = ford_car(CAR.FORD_FUSION_MK2)

  return car.CI.update([(car.nanos, [(address, bytes.fromhex(dat), 0)])])


class TestFordFusion(OpenpilotTestCase):
  def test_can_valid(self):
    car = ford_car(CAR.FORD_FUSION_MK2)

    assert car.read(silent_messages=("PowertrainData_10", "SteeringPinion_Data")).canValid

  def test_gear(self):
    assert read_frame(0x230, "0002000000000000").gearShifter == GearShifter.reverse

  def test_manual_gear(self):
    car = ford_car(CAR.FORD_FUSION_MK2, automatic=False)
    car.set_signals("BCM_Lamp_Stat_FD1", RvrseLghtOn_B_Stat=1)

    CS = car.read(silent_messages=("TransGearData",))

    assert CS.canValid
    assert CS.gearShifter == GearShifter.reverse

  def test_other_ford(self):
    car = ford_car(CAR.FORD_ESCAPE_MK4)
    car.set_signals("PowertrainData_10", TrnRng_D_Rq=3)
    car.set_signals("SteeringPinion_Data", StePinComp_An_Est=10., StePinCompAnEst_D_Qf=3)

    CS = car.read(silent_messages=("ParkAid_Data", "TransGearData"))

    assert CS.canValid
    assert CS.gearShifter == GearShifter.drive
    assert not CS.vehicleSensorsInvalid
    self.assertAlmostEqual(CS.steeringAngleDeg, 10., places=3)

  def test_steering_angle(self):
    CS = read_frame(0x3A8, "01003a1e00000000")

    assert not CS.vehicleSensorsInvalid
    self.assertAlmostEqual(CS.steeringAngleDeg, 487.8, places=3)

  def test_untrusted_steering_angle(self):
    car = ford_car(CAR.FORD_FUSION_MK2)

    for park_assist_state, steering_requested, angle in ((1, 0, 10.), (0, 1, 10.), (0, 0, 2276.6)):
      car.set_signals("ParkAid_Data", ApaSys_D_Stat=park_assist_state, EPASExtAngleStatReq=steering_requested, ExtSteeringAngleReq2=angle)

      assert car.read().vehicleSensorsInvalid, (park_assist_state, steering_requested, angle)
