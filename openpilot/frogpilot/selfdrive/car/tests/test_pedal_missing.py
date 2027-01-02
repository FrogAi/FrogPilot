from functools import partial

from opendbc.car.car_helpers import interfaces
from opendbc.car.gm.values import CAR
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.toyota.values import CAR as TOYOTA
from openpilot.common.params import ParamKeyFlag, Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

from openpilot.frogpilot.selfdrive.car.tests.test_honda_pedal import honda_params
from openpilot.frogpilot.selfdrive.car.tests.test_toyota_pedal import toyota_params
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params


class TestPedalMissing(OpenpilotTestCase):
  def setup_method(self):
    self.params = Params()
    self.params.put_bool("OpenpilotEnabledToggle", True, block=True)

  def drive(self, CP):
    # Every drive comes after a restart
    for flag in (ParamKeyFlag.CLEAR_ON_MANAGER_START, ParamKeyFlag.CLEAR_ON_ONROAD_TRANSITION):
      self.params.clear_all(flag)

    CarInterface = interfaces[CP.carFingerprint]
    Car(CI=CarInterface(CP), RI=CarInterface.RadarInterface(CP))

    selfdrived = SelfdriveD()
    selfdrived.step()

    return selfdrived

  def test_drives(self):
    for index, (get_params, candidate, pedal, refused, notice) in enumerate((
      (gm_params, CAR.CHEVROLET_BOLT_CC, True, False, False),
      (gm_params, CAR.CHEVROLET_BOLT_CC, False, True, True),
      (honda_params, HONDA.HONDA_ACCORD, False, False, True),
      (gm_params, CAR.CHEVROLET_BOLT_CC, False, True, True),
      (honda_params, HONDA.HONDA_CIVIC, True, False, False),
      (gm_params, CAR.CHEVROLET_BOLT_CC, False, False, False),
      (honda_params, HONDA.HONDA_CIVIC, False, True, True),
      (toyota_params, TOYOTA.TOYOTA_COROLLA, True, False, False),
      (partial(toyota_params, openpilot_long=False), TOYOTA.TOYOTA_COROLLA, False, False, False),
      (toyota_params, TOYOTA.TOYOTA_COROLLA, False, True, True),
      (partial(gm_params, alpha_long=True), CAR.CHEVROLET_BOLT_EUV, True, False, False),
      (partial(gm_params, alpha_long=True), CAR.CHEVROLET_BOLT_EUV, False, False, False))):
      selfdrived = self.drive(get_params(candidate, pedal=pedal))

      assert selfdrived.CP.passive == refused, index
      assert (selfdrived.AM.current_alert.alert_type == "pedalMissing/permanent") == refused, index
      assert (self.params.get("Offroad_PedalMissing") is not None) == notice, index

  def test_unavailable_drives(self):
    self.params.put("PedalCar", "HONDA_CIVIC", block=True)

    for dashcam_only, openpilot_enabled in ((False, False), (True, True)):
      self.params.put_bool("OpenpilotEnabledToggle", openpilot_enabled, block=True)

      CP = honda_params(HONDA.HONDA_CIVIC)
      CP.dashcamOnly = dashcam_only

      assert self.drive(CP).AM.current_alert.alert_type == "startupNoControl/permanent", dashcam_only
