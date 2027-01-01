import openpilot.cereal.messaging as messaging

from opendbc.can import CANPacker
from opendbc.car import Bus, gen_empty_fingerprint, structs
from opendbc.car.chrysler.interface import CarInterface
from opendbc.car.chrysler.values import CAR, DBC, CarControllerParams, ChryslerFlags
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.structs import car
from openpilot.common.parameterized import parameterized
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.selfdrived.events import ET
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

GearShifter = car.CarState.GearShifter

BUTTONS_ADDRESS = 0x23A
BUTTONS_ALT_ADDRESS = 0x23B
LKAS_COMMAND_ADDRESS = 0xA6

NEWER_EPS = b"68585109AB"
OLDER_EPS = b"68312176AE"

GEAR_STATES = {GearShifter.drive: 4, GearShifter.neutral: 2, GearShifter.park: 0, GearShifter.reverse: 1}


def drive(CI, gear, speed, angle=0., eps_fault=False, eps_steering=False):
  packer = CANPacker(DBC[CI.CP.carFingerprint][Bus.pt])

  # Longer than the 2 s the car controller waits before it asks the EPS to steer again
  for _ in range(300):
    CS = CI.update([(0, [
      packer.make_can_msg("EPS_3", 0, {"Activation_Status": 2 * eps_steering, "DASM_FAULT": eps_fault}),
      packer.make_can_msg("ESP_8", 0, {"Vehicle_Speed": speed * CV.MS_TO_KPH}),
      packer.make_can_msg("STEERING", 0, {"STEERING_ANGLE": angle}),
      packer.make_can_msg("Transmission_Status", 0, {"Gear_State": GEAR_STATES[gear]}),
    ])])

    _, can_sends = CI.apply(car.CarControl(latActive=True).as_reader(), 0)

    for address, dat, _ in can_sends:
      if address == LKAS_COMMAND_ADDRESS:
        steering_requested = dat[3] & 7 == 2

  return CS, steering_requested


def ram_params(candidate=CAR.RAM_1500_5TH_GEN, buttons_address=BUTTONS_ADDRESS, eps=NEWER_EPS):
  fingerprint = gen_empty_fingerprint()
  fingerprint[0][buttons_address] = 3

  return CarInterface.get_params(candidate, fingerprint, [structs.CarParams.CarFw(ecu="eps", fwVersion=eps)], False, False, False)


class TestRam1500Params(OpenpilotTestCase):
  @parameterized.expand([(b"21590101AB", True, 0.), (NEWER_EPS, True, 0.), (OLDER_EPS, False, 3.)])
  def test_eps_firmware(self, eps, newer_eps, min_steer_speed):
    CP = ram_params(eps=eps)

    assert bool(CP.flags & ChryslerFlags.RAM_1500_NEWER_EPS) == newer_eps
    assert CP.minSteerSpeed == min_steer_speed

  def test_platform(self):
    no_fingerprint_CP = CarInterface.get_non_essential_params(CAR.RAM_1500_5TH_GEN)

    assert no_fingerprint_CP.carFingerprint == CAR.RAM_1500_5TH_GEN
    assert ram_params().carFingerprint == CAR.RAM_1500_5TH_GEN_MODIFIED
    assert ram_params(CAR.RAM_1500_5TH_GEN_MODIFIED).to_dict() == ram_params().to_dict()

  def test_torque(self):
    CP = ram_params()

    steer_max = CarControllerParams(CP).STEER_MAX

    torque_tune = CP.lateralTuning.torque

    # Stock's 261 limit with its 2.0 and 0.05 tune, so each curve gets the torque stock sends
    self.assertAlmostEqual(steer_max / torque_tune.latAccelFactor, 130.5, delta=0.2)
    self.assertAlmostEqual(steer_max * torque_tune.friction, 13.05, delta=0.2)


class TestRam1500Steering(OpenpilotTestCase):
  def lateral_active(self, eps_steering):
    Params().put("CarParams", ram_params().to_bytes(), block=True)

    car_state = messaging.new_message("carState")
    car_state.carState.vEgo = 5.

    realfast_car_state = messaging.new_message("realfastCarState")
    realfast_car_state.realfastCarState.steeringAvailable = eps_steering

    selfdrive_state = messaging.new_message("selfdriveState")
    selfdrive_state.selfdriveState.active = True

    controls = Controls()
    controls.sm.update_msgs(0., [car_state.as_reader(), realfast_car_state.as_reader(), selfdrive_state.as_reader()])

    CC, _ = controls.state_control()

    return CC.latActive

  def test_lateral_active(self):
    assert self.lateral_active(True)
    assert not self.lateral_active(False)

  def test_low_speed_alert(self):
    CI = CarInterface(ram_params())

    card = Car(CI, CarInterface.RadarInterface(CI.CP))

    selfdrived = SelfdriveD(ram_params())
    selfdrived.initialized = True

    sock = messaging.sub_sock("realfastCarState", timeout=1000)

    for gear, speed, eps_steering, eps_fault, alert_speed in (
      (GearShifter.drive, 10., False, False, "32 mph"),
      (GearShifter.drive, 20., True, False, None),
      (GearShifter.drive, 20., False, True, None),
      (GearShifter.drive, 4., True, False, None),
      (GearShifter.drive, 0., False, False, "9 mph"),
      (GearShifter.drive, 4.8, True, False, "9 mph"),
      (GearShifter.drive, 5., True, False, None),
      (GearShifter.reverse, 1., False, False, "32 mph"),
    ):
      CS, _ = drive(CI, gear, speed, eps_fault=eps_fault, eps_steering=eps_steering)
      CS.canValid = True  # drive() sends only some of the truck's messages

      card.state_publish(CS, None)

      selfdrived.CS_prev = CS
      selfdrived.sm.update_msgs(0., [messaging.recv_one(sock)])
      selfdrived.update_events(CS)

      alerts = selfdrived.events.create_alerts([ET.WARNING], [selfdrived.CP, CS, selfdrived.sm, False, 300, 0])
      alert_texts = [alert.alert_text_1 for alert in alerts if alert.alert_type.startswith("belowSteerSpeed")]

      expected_texts = []
      if alert_speed is not None:
        expected_texts.append(f"Steer Assist Unavailable Below {alert_speed}")

      assert alert_texts == expected_texts, (gear, speed)
      assert selfdrived.sm["realfastCarState"].steeringAvailable == eps_steering, (gear, speed)

  def test_older_eps(self):
    CI = CarInterface(ram_params(eps=OLDER_EPS))

    card = Car(CI, CarInterface.RadarInterface(CI.CP))

    sm = messaging.SubMaster(["realfastCarState"])

    for speed, expected in ((3.1, True), (2.4, False)):
      CS, steering_requested = drive(CI, GearShifter.drive, speed)
      card.state_publish(CS, None)
      sm.update(0)

      assert steering_requested == expected, speed
      assert not sm.updated["realfastCarState"]

  def test_steering_request(self):
    CI = CarInterface(ram_params())

    for gear, speed, angle, expected in (
      (GearShifter.drive, 14.4, 0., False),
      (GearShifter.drive, 14.6, 0., True),
      (GearShifter.neutral, 14.6, 0., True),
      (GearShifter.drive, 0., 0., True),
      (GearShifter.reverse, 0., 0., False),
      (GearShifter.drive, 14.4, 0., False),
      (GearShifter.drive, 14.6, 0., True),
      (GearShifter.drive, 3., -499., True),
      (GearShifter.drive, 3., -501., False),
      (GearShifter.drive, 14.4, 0., False),
      (GearShifter.drive, 14.6, 0., True),
      (GearShifter.drive, 3., 501., False),
    ):
      _, steering_requested = drive(CI, gear, speed, angle=angle)

      assert steering_requested == expected, (gear, speed, angle)


class TestRamHD(OpenpilotTestCase):
  @parameterized.expand([(BUTTONS_ADDRESS, "CRUISE_BUTTONS"), (BUTTONS_ALT_ADDRESS, "CRUISE_BUTTONS_ALT")])
  def test_buttons(self, address, message):
    CP = ram_params(CAR.RAM_HD_5TH_GEN, address)

    CI = CarInterface(CP)

    packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])

    # The parser only keeps a message after its first read
    for counter in (4, 5):
      CS = CI.update([(0, [packer.make_can_msg(message, 0, {"ACC_Distance_Dec": 1, "COUNTER": counter})])])

    assert [event.type for event in CS.buttonEvents] == [car.CarState.ButtonEvent.Type.gapAdjustCruise]
    assert {BUTTONS_ADDRESS, BUTTONS_ALT_ADDRESS} & set(CI.can_parsers[Bus.pt].message_states) == {address}

    for button, value in (("cancel", 0x01), ("resume", 0x10)):
      CC = car.CarControl(cruiseControl={button: True}).as_reader()

      # Longer than the 0.05 s between presses
      can_sends = [can_send for _ in range(10) for can_send in CI.apply(CC, 0)[1]]

      assert {(sent, dat[0], dat[1] >> 4, bus) for sent, dat, bus in can_sends if sent in (BUTTONS_ADDRESS, BUTTONS_ALT_ADDRESS)} == {(address, value, 6, 2)}
