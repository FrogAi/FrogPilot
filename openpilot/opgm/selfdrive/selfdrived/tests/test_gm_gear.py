import openpilot.cereal.messaging as messaging

from opendbc.car.gm.values import CAR, GMFlags
from opendbc.car.honda.interface import CarInterface as HondaInterface
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.hardware import HARDWARE
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.events import ET
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params

EventName = log.OnroadEvent.EventName
GearShifter = car.CarState.GearShifter


class TestGMPlainDrive(OpenpilotTestCase):
  def events(self, CP, gear, single_pedal_mode=False):
    self.CS = car.CarState(canValid=True, cruiseState={"available": True}, gearShifter=gear).as_reader()

    self.selfdrived = SelfdriveD(CP)
    self.selfdrived.CS_prev = self.CS
    self.selfdrived.initialized = True

    if single_pedal_mode:
      opgm_car_state = messaging.new_message("opgmCarState")
      opgm_car_state.opgmCarState.singlePedalMode = True
      self.selfdrived.sm.update_msgs(0., [opgm_car_state.as_reader()])

    self.selfdrived.update_events(self.CS)

    return self.selfdrived.events

  def test_alert_text(self, mocker):
    for device_type, gear, no_entry_text, soft_disable_text in (
      ("mici", GearShifter.drive, "Needs Low or One-Pedal Driving", "Go Back to Low or One-Pedal Driving"),
      ("tizi", GearShifter.drive, "Needs L or One-Pedal Driving", "Go Back to L or One-Pedal Driving"),
      ("tizi", GearShifter.neutral, "Gear not D", "Gear not D"),
    ):
      mocker.patch.object(HARDWARE, "get_device_type", return_value=device_type)

      events = self.events(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True), gear)

      for event_type, text in ((ET.NO_ENTRY, no_entry_text), (ET.SOFT_DISABLE, soft_disable_text)):
        alerts = events.create_alerts([event_type], [self.selfdrived.CP, self.CS, self.selfdrived.sm, False, 300, 0])

        (alert,) = [alert for alert in alerts if alert.alert_type.startswith("wrongGear")]

        assert text in (alert.alert_text_1, alert.alert_text_2), (device_type, event_type)

  @parameterized.expand([
    (GearShifter.drive, False, True),
    (GearShifter.drive, True, False),
    (GearShifter.low, False, False),
    (GearShifter.manumatic, False, False),  # reported with the regen paddle held, when the pedal gets no gas
  ])
  def test_gears(self, gear, single_pedal_mode, refused):
    names = self.events(gm_params(CAR.CHEVROLET_BOLT_CC, pedal=True), gear, single_pedal_mode).names

    assert (EventName.wrongGear in names) == refused

  def test_other_cars(self):
    honda_CP = HondaInterface.get_non_essential_params(HONDA.HONDA_CIVIC)
    honda_CP.flags |= GMFlags.PEDAL_LONG.value

    for CP in (gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True), honda_CP):
      assert EventName.wrongGear not in self.events(CP, GearShifter.drive).names, CP.carFingerprint

      # Only pedal cars send it, so a car without it must still be able to turn openpilot on
      assert self.selfdrived.sm.all_checks(["opgmCarState"]), CP.carFingerprint
