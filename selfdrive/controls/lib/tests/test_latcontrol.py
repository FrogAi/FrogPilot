from parameterized import parameterized

from cereal import car, log
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.car.nissan.values import CAR as NISSAN
from openpilot.selfdrive.car.tesla.values import CAR as TESLA
from openpilot.selfdrive.car.volkswagen.values import CAR as VOLKSWAGEN
from openpilot.selfdrive.controls.lib.drive_helpers import MAX_CURVATURE
from openpilot.selfdrive.controls.lib.latcontrol_pid import LatControlPID
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.selfdrive.controls.lib.latcontrol_angle import LatControlAngle
from openpilot.selfdrive.controls.lib.latcontrol_curvature import LatControlCurvature
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel


class TestLatControl:

  @parameterized.expand([(HONDA.HONDA_CIVIC, LatControlPID), (TOYOTA.TOYOTA_RAV4, LatControlTorque),  (NISSAN.NISSAN_LEAF, LatControlAngle),
                         (VOLKSWAGEN.VOLKSWAGEN_ID4_MK2, LatControlCurvature)])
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

    # Saturate for curvature limited and controller limited
    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 0, True, 0.2)
    assert lac_log.saturated

    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 0, False, 0.2)
    assert not lac_log.saturated

    for _ in range(1000):
      _, _, lac_log = controller.update(True, CS, VM, params, False, 1, False, 0.2)
    assert lac_log.saturated

  def test_angle_saturation(self):
    CarInterface, CarController, CarState = interfaces[TESLA.TESLA_MODEL_3]
    CP = CarInterface.get_non_essential_params(TESLA.TESLA_MODEL_3)
    CS = car.CarState.new_message(vEgo=30.)
    VM = VehicleModel(CP)

    for steer_limited, curvature in ((True, 0.), (False, 0.01)):
      controller = LatControlAngle(CP, CarInterface(CP, CarController, CarState))
      for _ in range(1000):
        _, _, lac_log = controller.update(True, CS, VM, log.LiveParametersData.new_message(), steer_limited, curvature, False, 0.2)

      assert lac_log.saturated == steer_limited

  def test_pid_keeps_correction(self):
    CarInterface, CarController, CarState = interfaces[HONDA.HONDA_CIVIC]
    CP = CarInterface.get_non_essential_params(HONDA.HONDA_CIVIC)
    VM = VehicleModel(CP)

    controller = LatControlPID(CP, CarInterface(CP, CarController, CarState))

    def update(active, steering_pressed, steer_limited=False, v_ego=20.):
      if not active:
        controller.reset()

      CS = car.CarState.new_message(steeringPressed=steering_pressed, vEgo=v_ego)

      for _ in range(100):
        _, _, lac_log = controller.update(active, CS, VM, log.LiveParametersData.new_message(), steer_limited, 1e-4, False, 0.2)

      return lac_log.i

    learned = update(True, False)

    assert learned != 0.
    assert update(True, True) == learned
    assert update(True, False, steer_limited=True) == learned
    assert update(True, False, v_ego=4.) == learned

    update(False, False)

    assert update(True, True) == learned

  def test_curvature_correction(self):
    CarInterface, CarController, CarState = interfaces[HONDA.HONDA_CIVIC]
    CP = CarInterface.get_non_essential_params(HONDA.HONDA_CIVIC)
    CP.lateralTuning.pid.kf = 1.
    VM = VehicleModel(CP)

    controller = LatControlCurvature(CP, CarInterface(CP, CarController, CarState))

    def update(active, steering_pressed, desired_curvature=1e-3):
      CS = car.CarState.new_message(steeringPressed=steering_pressed, vEgo=20.)

      for _ in range(100):
        _, output_curvature, lac_log = controller.update(active, CS, VM, log.LiveParametersData.new_message(), False, desired_curvature, False, 0.2)

      return output_curvature, lac_log.i

    # The wheel stays straight, so openpilot keeps asking for more, but not against the driver
    corrected, learned = update(True, False)

    assert corrected > 1e-3
    assert learned > 0.
    assert update(True, True) == (1e-3, 0.)
    assert update(True, False) == (corrected, learned)
    assert update(False, False) == (0., 0.)

    # Never past what openpilot may ask of any car
    assert update(True, False, desired_curvature=1.)[0] == MAX_CURVATURE
