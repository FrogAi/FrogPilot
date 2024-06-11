from parameterized import parameterized

from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.honda.carstate import get_can_messages
from openpilot.selfdrive.car.honda.hondacan import CanBus
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR, HondaFlags

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_SENSOR_ADDRESS, sent_to

BRAKE_MODULE_ADDRESS = 0x1be
CVT_ADDRESS = 0x191
CVT_ALT_ADDRESS = 0x1a3
HYBRID_ADDRESS = 0x184
STEERING_ADDRESS = 0xe4

FACTORY_EPS = b"39990-TVA-A160\x00\x00"
FLASHED_EPS = b"39990,TVA-A160\x00\x00"

FACTORY_TUNE_CAR = {CAR.ACURA_ILX, CAR.ACURA_RDX, CAR.ACURA_RDX_3G, CAR.ACURA_RDX_3G_MMR, CAR.HONDA_CIVIC_2022, CAR.HONDA_CIVIC_BOSCH,
                    CAR.HONDA_CIVIC_BOSCH_DIESEL, CAR.HONDA_CRV, CAR.HONDA_CRV_EU, CAR.HONDA_CRV_HYBRID, CAR.HONDA_E, CAR.HONDA_FIT, CAR.HONDA_FREED,
                    CAR.HONDA_HRV, CAR.HONDA_HRV_3G, CAR.HONDA_INSIGHT, CAR.HONDA_ODYSSEY, CAR.HONDA_ODYSSEY_CHN, CAR.HONDA_PILOT, CAR.HONDA_RIDGELINE}
STEERED_CAR = FACTORY_TUNE_CAR | {CAR.HONDA_ACCORD, CAR.HONDA_CIVIC, CAR.HONDA_CRV_5G}


def honda_params(candidate, eps_version, experimental_long=False, is_release=False, messages=()):
  Params().put_bool("IsReleaseBranch", is_release)

  fingerprint = gen_empty_fingerprint()
  fingerprint[0] = fingerprint[1] = dict.fromkeys(messages, 8)

  car_fw = [car.CarParams.CarFw.new_message(ecu="eps", fwVersion=eps_version)]

  return CarInterface.get_params(candidate, fingerprint, car_fw, docs=False, experimental_long=experimental_long)


class HondaCar(SimulatedCar):
  def __init__(self, CP):
    super().__init__(CP, CanBus(CP).pt)


class TestHondaEPS:
  @parameterized.expand([
    (CAR.HONDA_ACCORD, (), 0.3, 0.09),
    (CAR.HONDA_CIVIC, (), 0.3, 0.1),
    (CAR.HONDA_CIVIC, (PEDAL_SENSOR_ADDRESS,), 0.3, 0.1),
    (CAR.HONDA_CRV_5G, (), 0.21, 0.07),
    *((candidate, (), None, None) for candidate in sorted(FACTORY_TUNE_CAR)),
  ])
  def test_car_params(self, candidate, messages, kp, ki):
    CP = honda_params(candidate, FLASHED_EPS, is_release=True, messages=messages)

    expected = honda_params(candidate, FACTORY_EPS, is_release=True, messages=messages)
    expected.carFingerprint = f"{candidate}_MODIFIED"
    expected.flags |= HondaFlags.MODIFIED_EPS.value

    if kp is not None:
      expected.lateralParams = CP.lateralParams  # test_command checks these
      expected.lateralTuning.pid.kiBP, expected.lateralTuning.pid.kiV = [[0.], [ki]]
      expected.lateralTuning.pid.kpBP, expected.lateralTuning.pid.kpV = [[0.], [kp]]

    assert CP.to_dict() == expected.to_dict()

  @parameterized.expand([
    (CAR.HONDA_ACCORD, (), 0.5, 2048),
    (CAR.HONDA_ACCORD, (), 1., 4096),
    (CAR.HONDA_CIVIC, (), 0.5, 2898),
    (CAR.HONDA_CIVIC, (), 1., 3840),
    (CAR.HONDA_CIVIC, (PEDAL_SENSOR_ADDRESS,), 1., 3840),
    (CAR.HONDA_CRV_5G, (), 0.5, 2979),
    (CAR.HONDA_CRV_5G, (), 1., 3840),
  ])
  def test_command(self, candidate, messages, output, command):
    for direction in (-1, 1):
      honda_car = HondaCar(honda_params(candidate, FLASHED_EPS, messages=messages))

      sent = sent_to(honda_car.run(40, steer=direction * output), STEERING_ADDRESS)

      assert honda_car.decode(sent[-1])["STEER_TORQUE"] == -direction * command, direction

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

    assert CP.lateralParams.to_dict() == stock_CP.lateralParams.to_dict()
    assert CP.lateralTuning.to_dict() == stock_CP.lateralTuning.to_dict()

  # Some of the car code goes by each of these cars' names
  @parameterized.expand([
    (CAR.ACURA_ADX, ()),
    (CAR.ACURA_MDX_4G, (BRAKE_MODULE_ADDRESS,)),
    (CAR.ACURA_RDX_3G_MMR, ()),
    (CAR.HONDA_ACCORD, (CVT_ADDRESS,)),
    (CAR.HONDA_ACCORD, (HYBRID_ADDRESS,)),
    (CAR.HONDA_CIVIC_2022, (CVT_ALT_ADDRESS,)),
    (CAR.HONDA_CIVIC_2022, (HYBRID_ADDRESS,)),
    (CAR.HONDA_CIVIC_BOSCH, ()),
    (CAR.HONDA_HRV_3G, (CVT_ALT_ADDRESS,)),
    (CAR.HONDA_ODYSSEY_5G_MMR, ()),
  ])
  def test_same_car(self, candidate, messages):
    outputs = []
    for eps_version in (FACTORY_EPS, FLASHED_EPS):
      honda_car = HondaCar(honda_params(candidate, eps_version, experimental_long=True, messages=messages))
      honda_car.set_signals("BRAKE_MODULE", CRUISE_FAULT=1)
      honda_car.set_signals("STEER_STATUS", STEER_STATUS=1)  # the MDX's lowest steering speed
      honda_car.set_speed(72.)

      gearbox_msg = honda_car.CI.CS.gearbox_msg

      outputs.append([gearbox_msg, get_can_messages(honda_car.CP, gearbox_msg), honda_car.read().to_dict(), honda_car.run(40, accel=-0.3, steer=1.),
                      honda_car.run(40, accel=1., steer=1.)])

    stock_output, flashed_output = outputs

    assert flashed_output == stock_output
