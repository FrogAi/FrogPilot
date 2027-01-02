import openpilot.cereal.messaging as messaging

from opendbc.car.gm.values import CAR
from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params, hyundai_params


class TestGMPlannerFCW(OpenpilotTestCase):
  def start(self, CP):
    self.selfdrived = SelfdriveD(CP)
    self.selfdrived.initialized = True

    plan = messaging.new_message("longitudinalPlan")
    plan.longitudinalPlan.fcw = True
    self.selfdrived.sm.update_msgs(0., [plan.as_reader()])

  def step(self, enabled, **driver):
    self.selfdrived.enabled = enabled
    self.selfdrived.update_events(car.CarState(**{"cruiseState": {"available": True}, **driver}).as_reader())

    return log.OnroadEvent.EventName.fcw in self.selfdrived.events.names

  @parameterized.expand([
    ("brakePressed", True),
    ("buttonEvents", [{"pressed": True, "type": "cancel"}]),
    ("cruiseState", {"available": False}),
    ("gasPressed", True),
    ("regenBraking", True),
  ])
  def test_driver_takes_over(self, field, value):
    for enabled in (True, False):
      self.start(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True))
      self.step(True)

      assert self.step(False), enabled

      self.step(enabled, **{field: value})

      assert not self.step(False), enabled

  def test_never_enabled(self):
    self.start(gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True))

    assert not self.step(False)

  def test_other_cars(self):
    for CP in (gm_params(CAR.CHEVROLET_BOLT_CC), hyundai_params()):
      self.start(CP)

      assert self.step(True), CP.carFingerprint
      assert not self.step(False), CP.carFingerprint
