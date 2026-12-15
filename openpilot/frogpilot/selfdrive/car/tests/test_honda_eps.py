from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.honda.interface import CarInterface
from opendbc.car.honda.values import CAR, HondaFlags
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import sent_to
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import PEDAL_SENSOR_ADDRESS

BRAKE_MODULE_ADDRESS = 0x1be
HYBRID_ADDRESS = 0x184
STEERING_ADDRESS = 0xe4

FACTORY_EPS = b"39990-TVA-A160\x00\x00"
FLASHED_EPS = b"39990,TVA-A160\x00\x00"

STEERED_CAR = {CAR.HONDA_ACCORD, CAR.HONDA_CIVIC, CAR.HONDA_CIVIC_BOSCH, CAR.HONDA_CRV_5G, CAR.HONDA_INSIGHT}


def honda_params(candidate, eps_version, alpha_long=False, is_release=False, messages=()):
  fingerprint = gen_empty_fingerprint()
  fingerprint[0] = fingerprint[1] = dict.fromkeys(messages, 8)

  car_fw = [structs.CarParams.CarFw(ecu="eps", fwVersion=eps_version)]

  return CarInterface.get_params(candidate, fingerprint, car_fw, alpha_long, is_release, False)


class TestHondaEPS(OpenpilotTestCase):
  @parameterized.expand([
    (CAR.HONDA_ACCORD, (), 0.3, 0.09),
    (CAR.HONDA_CIVIC, (), 0.3, 0.1),
    (CAR.HONDA_CIVIC, (PEDAL_SENSOR_ADDRESS,), 0.3, 0.1),
    (CAR.HONDA_CIVIC_BOSCH, (), None, None),
    (CAR.HONDA_CRV_5G, (), 0.21, 0.07),
    (CAR.HONDA_INSIGHT, (), None, None),
  ])
  def test_car_params(self, candidate, messages, kp, ki):
    expected = honda_params(candidate, FACTORY_EPS, messages=messages)
    expected.carFingerprint = f"{candidate}_MODIFIED"
    expected.flags |= HondaFlags.MODIFIED_EPS.value

    if kp is not None:
      expected.lateralTuning.pid.kiBP, expected.lateralTuning.pid.kiV = [[0.], [ki]]
      expected.lateralTuning.pid.kpBP, expected.lateralTuning.pid.kpV = [[0.], [kp]]

    assert honda_params(candidate, FLASHED_EPS, messages=messages).to_dict() == expected.to_dict()

  @parameterized.expand([
    (CAR.HONDA_CIVIC, (), 0.32, 2560),
    (CAR.HONDA_CIVIC, (PEDAL_SENSOR_ADDRESS,), 1., 3840),
    (CAR.HONDA_CRV_5G, (), 0.256, 2560),
    (CAR.HONDA_CRV_5G, (), 1., 3840),
  ])
  def test_command(self, candidate, messages, output, command):
    for direction in (-1, 1):
      car = SimulatedCar(honda_params(candidate, FLASHED_EPS, messages=messages))

      sent = sent_to(car.run(40, torque=direction * output), STEERING_ADDRESS)

      assert car.decode(sent[-1])["STEER_TORQUE"] == -direction * command, direction

  def test_factory_eps(self):
    for candidate in STEERED_CAR:
      assert honda_params(candidate, FACTORY_EPS).to_dict() == CarInterface.get_non_essential_params(candidate).to_dict(), candidate

  def test_other_cars(self):
    for candidate in CAR:
      if candidate not in STEERED_CAR and not candidate.endswith("_MODIFIED"):
        for is_release in (False, True):
          expected = honda_params(candidate, FACTORY_EPS, is_release=is_release)

          if is_release:
            expected.dashcamOnly = True
          else:
            expected.carFingerprint = f"{candidate}_MODIFIED"
            expected.flags |= HondaFlags.MODIFIED_EPS.value

          assert honda_params(candidate, FLASHED_EPS, is_release=is_release).to_dict() == expected.to_dict(), (candidate, is_release)

  def test_pedal_only(self):
    CP = honda_params(CAR.HONDA_CIVIC, FACTORY_EPS, messages=(PEDAL_SENSOR_ADDRESS,))
    stock_CP = honda_params(CAR.HONDA_CIVIC, FACTORY_EPS)

    assert CP.lateralTuning.to_dict() == stock_CP.lateralTuning.to_dict()

  @parameterized.expand([CAR.ACURA_ADX, CAR.ACURA_MDX_4G, CAR.HONDA_ACCORD, CAR.HONDA_CIVIC_2022, CAR.HONDA_CIVIC_BOSCH])
  def test_same_car(self, candidate):
    outputs = []
    for eps_version in (FACTORY_EPS, FLASHED_EPS):
      car = SimulatedCar(honda_params(candidate, eps_version, alpha_long=True, messages=(BRAKE_MODULE_ADDRESS, HYBRID_ADDRESS)))
      car.set_signals("BRAKE_MODULE", CRUISE_FAULT=1)
      car.set_signals("STEER_STATUS", STEER_STATUS=1)  # the MDX's lowest steering speed
      car.set_speed(72.)

      outputs.append([car.read().to_dict(), car.run(40, accel=-0.3, torque=1.)])

    stock_output, flashed_output = outputs

    assert flashed_output == stock_output
