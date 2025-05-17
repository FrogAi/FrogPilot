from parameterized import parameterized

from cereal import car, log
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.car.nissan.values import CAR as NISSAN
from openpilot.selfdrive.car.tesla.values import CAR as TESLA
from openpilot.selfdrive.controls.lib.latcontrol_pid import LatControlPID
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.selfdrive.controls.lib.latcontrol_angle import LatControlAngle
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel
from openpilot.common.mock.generators import generate_liveLocationKalman


class TestLatControl:

  @parameterized.expand([(HONDA.HONDA_CIVIC, LatControlPID), (TOYOTA.TOYOTA_RAV4, LatControlTorque),  (NISSAN.NISSAN_LEAF, LatControlAngle)])
  def test_saturation(self, car_name, controller):
    CarInterface, CarController, CarState = interfaces[car_name]
    CP = CarInterface.get_non_essential_params(car_name)
    CI = CarInterface(CP, CarController, CarState)
    VM = VehicleModel(CP)

    controller = controller(CP, CI)

    CS = car.CarState.new_message()
    CS.vEgo = 30
    CS.steeringPressed = False

    params = log.LiveParametersData.new_message()

    llk = generate_liveLocationKalman()
    # Saturate for curvature limited and controller limited
    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 0, llk, True)
    assert lac_log.saturated

    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 0, llk, False)
    assert not lac_log.saturated

    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 1, llk, False)
    assert lac_log.saturated

  def test_angle_saturation(self):
    CarInterface, CarController, CarState = interfaces[TESLA.TESLA_MODEL_3]
    CP = CarInterface.get_non_essential_params(TESLA.TESLA_MODEL_3)
    CS = car.CarState.new_message(vEgo=30.)
    VM = VehicleModel(CP)

    for steer_limited, curvature in ((True, 0.), (False, 0.01)):
      controller = LatControlAngle(CP, CarInterface(CP, CarController, CarState))
      for _ in range(1000):
        _, _, lac_log = controller.update(True, CS, VM, log.LiveParametersData.new_message(), steer_limited, curvature, None, False)

      assert lac_log.saturated == steer_limited
