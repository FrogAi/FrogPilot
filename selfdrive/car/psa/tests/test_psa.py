from operator import attrgetter

import pytest

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.fw_versions import match_fw_to_car
from openpilot.selfdrive.car.psa.carcontroller import CarController
from openpilot.selfdrive.car.psa.carstate import CarState
from openpilot.selfdrive.car.psa.interface import CarInterface
from openpilot.selfdrive.car.psa.values import CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda.tests.libpanda import libpanda_py


def setup_car():
  CP = CarInterface.get_non_essential_params(CAR.PSA_PEUGEOT_508)

  return CarInterface(CP, CarController, CarState), CANPacker(DBC[CP.carFingerprint]["pt"])


class TestPsa:
  def test_records(self):
    for release in (False, True):
      Params().put_bool("IsReleaseBranch", release)

      assert CarInterface.get_params(CAR.PSA_PEUGEOT_508, gen_empty_fingerprint(), [], experimental_long=False, docs=False).dashcamOnly == release

  @pytest.mark.parametrize("message, bus, values, field, value", [
    ("DRIVER", 2, {"GAS_PEDAL": 5}, "gasPressed", True),
    ("Dat_BSI", 2, {"P013_MainBrake": 1}, "brakePressed", True),
    ("HS2_DAT7_BSI_612", 2, {"CDE_CLG_ET_HDC": 1}, "leftBlinker", True),
    ("HS2_DAT_MDD_CMD_452", 1, {"LONGITUDINAL_REGULATION_TYPE": 3}, "cruiseState.nonAdaptive", False),
    ("HS2_DAT_MDD_CMD_452", 1, {"RVV_ACC_ACTIVATION_REQ": 1}, "cruiseState.enabled", True),
  ])
  def test_signals(self, message, bus, values, field, value):
    CI, packer = setup_car()

    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg(message, bus, values)])])

    assert attrgetter(field)(CS) == value

  @pytest.mark.parametrize("wmi, line, year, expected", [
    ("VR3", "F", "J", {CAR.PSA_PEUGEOT_508}), ("VR3", "F", "L", {CAR.PSA_PEUGEOT_508}),
    ("VR3", "F", "M", set()), ("VR3", "U", "K", set()), ("VXK", "F", "K", set()),  # can be a 308 or 408, a 208, and an Opel
  ])
  def test_vin_match(self, wmi, line, year, expected):
    car_fw = [car.CarParams.CarFw(ecu="abs", address=0x6ad, brand="psa", fwVersion=b"0" * 18)]

    assert match_fw_to_car(car_fw, f"{wmi}{line}00000{year}0000000", log=False)[1] == expected


class TestPsaSteering:
  """Runs the controller against the panda's own code"""

  def setup_method(self):
    self.CI, self.packer = setup_car()
    self.sent = CANParser(DBC[CAR.PSA_PEUGEOT_508]["pt"], [("LANE_KEEP_ASSIST", 0)], 0)
    self.safety = libpanda_py.libpanda
    self.safety.set_safety_hooks(self.CI.CP.safetyConfigs[0].safetyModel.raw, self.CI.CP.safetyConfigs[0].safetyParam)
    self.safety.init_tests()

    self.eps_active = False
    self.frame = 0
    self.refused = 0
    self.wheel = 0.

  def step(self, speed, target, lat_active=True, driver_torque=0):
    """Runs 10 ms with an EPS that steers once it's asked to and lets go when the driver turns the wheel. Returns the last command"""
    can = [self.packer.make_can_msg("IS_DAT_DIRA", 0, {"EPS_STATE_LKA": 2 + self.eps_active}),
           self.packer.make_can_msg("STEERING", 0, {"DRIVER_TORQUE": driver_torque}),
           self.packer.make_can_msg("STEERING_ALT", 2, {"ANGLE": self.wheel})]
    if self.frame % 4 == 0:
      can.append(self.packer.make_can_msg("HS2_DYN_ABR_38D", 0, {"VITESSE_VEHICULE_ROUES": speed * CV.MS_TO_KPH}))
    CC = car.CarControl.new_message(enabled=True, latActive=lat_active, actuators={"steeringAngleDeg": target})
    self.CI.update(CC, [can_list_to_can_capnp(can)])
    can_sends = self.CI.apply(CC.as_reader(), 0)[1]

    self.safety.set_timer(self.frame * 10_000)
    self.safety.set_controls_allowed(True)
    for addr, _, dat, bus in can:
      self.safety.safety_rx_hook(libpanda_py.make_CANPacket(addr, bus, dat))
    for addr, _, dat, bus in can_sends:
      self.refused += not self.safety.safety_tx_hook(libpanda_py.make_CANPacket(addr, bus, dat))

    self.sent.update_strings([can_list_to_can_capnp(can_sends)])
    cmd = self.sent.vl["LANE_KEEP_ASSIST"]
    self.eps_active = cmd["TORQUE_FACTOR"] > 0 and driver_torque == 0 and (self.eps_active or cmd["STATUS"] == 4)
    if self.eps_active:
      self.wheel += (cmd["SET_ANGLE"] - self.wheel) * 0.13
    self.frame += 1

    return cmd

  def test_driver_turns_against_steering(self):
    for _ in range(100):
      self.step(20, 10)

    assert self.eps_active

    # the command follows the wheel without torque
    for frame in range(100):
      self.wheel -= 0.2
      cmd = self.step(20, 10, driver_torque=-3)
      if frame >= 10:
        assert cmd["TORQUE_FACTOR"] == 0
        assert cmd["SET_ANGLE"] == pytest.approx(self.wheel, abs=1)

    # and steers again from where the driver left it
    left_at = self.wheel
    for _ in range(30):
      cmd = self.step(20, 10)
      if self.eps_active:
        break

    assert self.eps_active
    assert cmd["SET_ANGLE"] == pytest.approx(left_at, abs=0.1)
    assert self.refused == 0

  @pytest.mark.parametrize("speed, accel, wheel", [
    (2, 4, 0), (12, 4, 0), (25, -8, 0),  # speeding up and braking in a turn at the limit
    (10, 0, 300), (30, 0, 40),  # engaging in a turn past the limit
  ])
  def test_panda_never_refuses_steering(self, speed, accel, wheel):
    self.wheel = wheel
    steering = 0
    for frame in range(460):
      if frame > 260:
        speed += accel * 0.01
      self.step(speed, 500, lat_active=frame >= 60)
      steering += self.eps_active
      # the wheel turns back while nothing steers it
      if frame >= 60 and not self.eps_active:
        self.wheel *= 0.98

    assert self.refused == 0
    assert steering > 250
