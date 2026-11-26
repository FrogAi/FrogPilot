import math
import numpy as np
import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.numpy_fast import interp
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.honda.carcontroller import CarController, compute_bosch_gas
from openpilot.selfdrive.car.honda.carstate import CarState
from openpilot.selfdrive.car.honda.hondacan import CanBus
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.values import CAR, DBC, CarControllerParams, HondaFlags
from openpilot.selfdrive.controls.lib.longitudinal_planner import A_CRUISE_MIN
from openpilot.selfdrive.pandad import can_list_to_can_capnp


def honda_params(candidate, flags):
  return CarControllerParams(car.CarParams.new_message(carFingerprint=candidate, flags=int(flags), lateralParams={"torqueBP": [0], "torqueV": [0]}))


class TestHondaBoschCoast:
  def setup_method(self):
    self.hybrid = honda_params(CAR.HONDA_ACCORD, HondaFlags.BOSCH | HondaFlags.HYBRID)
    self.default = honda_params(CAR.HONDA_ACCORD, HondaFlags.BOSCH)

  def test_only_accord_hybrid(self):
    for candidate in CAR:
      for flags in (HondaFlags.BOSCH, HondaFlags.BOSCH | HondaFlags.HYBRID):
        params = honda_params(candidate, flags)
        expected = candidate == CAR.HONDA_ACCORD and bool(flags & HondaFlags.HYBRID)
        assert bool(len(params.BOSCH_COAST_GAS_LOOKUP_BP)) == expected, candidate

  def test_default_lookup_unchanged(self):
    for v_ego in (0., 5., 30.):
      for accel in np.linspace(-3.5, 2.0, 56):
        for braking in (False, True):
          gas, min_gas_accel = compute_bosch_gas(self.default, accel, v_ego, braking)
          assert gas == interp(accel, CarControllerParams.BOSCH_GAS_LOOKUP_BP, CarControllerParams.BOSCH_GAS_LOOKUP_V)
          assert min_gas_accel == CarControllerParams.BOSCH_GAS_LOOKUP_BP[0]

  def test_coast_instead_of_brake_at_speed(self):
    # mild requests coast on regen instead of lighting the brake lights
    gas, min_gas_accel = compute_bosch_gas(self.hybrid, -0.3, 20., False)
    assert min_gas_accel == -0.45 and -0.3 > min_gas_accel
    assert 0 < gas < 40
    assert compute_bosch_gas(self.hybrid, -0.45, 20., False)[0] == 0

  def test_brake_request(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][0x184] = 8

    CP = CarInterface.get_params(CAR.HONDA_ACCORD, fingerprint, [], docs=False, experimental_long=True)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("ACC_CONTROL", 0)], CanBus(CP).pt)

    wheel_speeds = packer.make_can_msg("WHEEL_SPEEDS", CanBus(CP).pt, {f"WHEEL_SPEED_{wheel}": 72 for wheel in ("FL", "FR", "RL", "RR")})
    CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([wheel_speeds])])

    for accel, brake_request in ((-0.3, 0), (-0.46, 1), (-0.42, 1)):
      CC = car.CarControl.new_message(enabled=True, longActive=True)
      CC.actuators.accel = accel

      # The message goes out every other frame
      for _ in range(2):
        _, sends = CI.apply(CC.as_reader(), 0)
        parser.update_strings([can_list_to_can_capnp(sends)])

      assert parser.vl["ACC_CONTROL"]["BRAKE_REQUEST"] == brake_request, accel
      assert (parser.vl["ACC_CONTROL"]["GAS_COMMAND"] == -30000) == brake_request, accel

  def test_brake_point_above_cruise_min(self):
    # cruise never asks for less than A_CRUISE_MIN when over set speed; it must still be able to brake
    assert self.hybrid.BOSCH_COAST_GAS_LOOKUP_BP[0] > A_CRUISE_MIN

  def test_hysteresis(self):
    assert math.isclose(compute_bosch_gas(self.hybrid, -0.42, 20., True)[1], -0.40)
    assert math.isclose(compute_bosch_gas(self.hybrid, -0.42, 20., False)[1], -0.45)

  def test_default_lookup_at_low_speed(self):
    # near a stop, weak requests keep a brake request (and creep handling) instead of adding gas
    for v_ego in np.linspace(0., 4., 9):
      for accel in np.linspace(-3.5, 2.0, 56):
        for braking in (False, True):
          assert compute_bosch_gas(self.hybrid, accel, v_ego, braking) == compute_bosch_gas(self.default, accel, v_ego, braking)

  def test_blend(self):
    _, min_gas_accel = compute_bosch_gas(self.hybrid, 0., 5., False)
    assert math.isclose(min_gas_accel, (-0.2 - 0.45) / 2)
    _, min_gas_accel = compute_bosch_gas(self.hybrid, 0., 5., True)
    assert math.isclose(min_gas_accel, (-0.2 - 0.45) / 2 + 0.025)

  def test_accel_requests_unchanged(self):
    for v_ego in (0., 5., 30.):
      for accel in np.linspace(0., 2.0, 21):
        assert compute_bosch_gas(self.hybrid, accel, v_ego, False)[0] == pytest.approx(compute_bosch_gas(self.default, accel, v_ego, False)[0])

  def test_gas_monotonic(self):
    for v_ego in (0., 5., 30.):
      gas = [compute_bosch_gas(self.hybrid, accel, v_ego, False)[0] for accel in np.linspace(-3.5, 2.0, 111)]
      assert all(b >= a for a, b in zip(gas[:-1], gas[1:], strict=True))
