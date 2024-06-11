import cereal.messaging as messaging

from functools import partial

from openpilot.common.params import ParamKeyType, Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.gm.values import CAR
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.car.toyota.interface import CarInterface as ToyotaInterface
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.controls.controlsd import Controls

from openpilot.frogpilot.selfdrive.car.tests.test_honda_pedal import honda_params
from openpilot.frogpilot.selfdrive.car.tests.test_toyota_pedal import SMART_DSU_ADDRESS
from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_SENSOR_ADDRESS
from openpilot.opgm.selfdrive.controls.tests.test_gm_cruise import gm_params


def toyota_params(pedal=True, smart_dsu=False):
  fingerprint = gen_empty_fingerprint()

  if pedal:
    fingerprint[0][PEDAL_SENSOR_ADDRESS] = 6

  if smart_dsu:
    fingerprint[0][SMART_DSU_ADDRESS] = 8

  return ToyotaInterface.get_params(TOYOTA.TOYOTA_RAV4, fingerprint, [], docs=False, experimental_long=False)


class TestPedalMissing:
  def setup_method(self):
    self.params = Params()
    self.params.put_bool("OpenpilotEnabledToggle", True)

  def drive(self, CP):
    # Every drive comes after a restart
    for key_type in (ParamKeyType.CLEAR_ON_MANAGER_START, ParamKeyType.CLEAR_ON_ONROAD_TRANSITION):
      self.params.clear_all(key_type)

    CarInterface, CarController, CarState = interfaces[CP.carFingerprint]
    Car(CI=CarInterface(CP, CarController, CarState))

    controls = Controls()
    sock = messaging.sub_sock("controlsState", timeout=1000)
    controls.step()

    return controls.CP.safetyConfigs[0].safetyModel == "noOutput", messaging.recv_one(sock).controlsState.alertType

  def test_drives(self):
    for index, (get_params, candidate, pedal, refused, notice) in enumerate((
      (gm_params, CAR.CHEVROLET_BOLT_CC, True, False, False),
      (gm_params, CAR.CHEVROLET_BOLT_CC, False, True, True),
      (honda_params, HONDA.HONDA_ACCORD, False, False, True),
      (gm_params, CAR.CHEVROLET_BOLT_CC, False, True, True),
      (honda_params, HONDA.HONDA_CIVIC, True, False, False),
      (gm_params, CAR.CHEVROLET_BOLT_CC, False, False, False),
      (honda_params, HONDA.HONDA_CIVIC, False, True, True),
      (partial(gm_params, experimental_long=True), CAR.CHEVROLET_BOLT_EUV, True, False, False),
      (partial(gm_params, experimental_long=True), CAR.CHEVROLET_BOLT_EUV, False, False, False))):
      no_output, alert_type = self.drive(get_params(candidate, pedal=pedal))

      assert no_output == refused, index
      assert (alert_type == "pedalMissing/permanent") == refused, index
      assert (self.params.get("Offroad_PedalMissing") is not None) == notice, index

  def test_toyota_setups(self):
    # The pedal comes out, then the SmartDSU does, and the car's own cruise gets the speed back
    for setup, refused in (({"pedal": False, "smart_dsu": True}, True), ({}, False)):
      self.drive(toyota_params(smart_dsu=True))

      assert self.drive(toyota_params(**setup))[0] == refused, setup

  def test_unavailable_drives(self):
    self.params.put("PedalCar", "HONDA_CIVIC")

    for dashcam_only, openpilot_enabled in ((False, False), (True, True)):
      self.params.put_bool("OpenpilotEnabledToggle", openpilot_enabled)

      CP = honda_params(HONDA.HONDA_CIVIC)
      CP.dashcamOnly = dashcam_only

      assert self.drive(CP) == (True, "startupNoControl/permanent"), dashcam_only
