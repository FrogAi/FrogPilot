import pytest

import cereal.messaging as messaging

from parameterized import parameterized

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.chrysler.carcontroller import CarController
from openpilot.selfdrive.car.chrysler.carstate import CarState
from openpilot.selfdrive.car.chrysler.interface import CarInterface
from openpilot.selfdrive.car.chrysler.values import CAR, DBC, RAM_DT, RAM_HD, CarControllerParams, ChryslerFlags
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.controls.lib.events import ET, below_steer_speed_alert

EventName = car.CarEvent.EventName
GearShifter = car.CarState.GearShifter

BUTTONS_ADDRESS = 0x23A
BUTTONS_ALT_ADDRESS = 0x23B
LKAS_COMMAND_ADDRESS = 0xA6

NEWER_EPS = b"68585109AB"
OLDER_EPS = b"68312176AE"

GEAR_STATES = {GearShifter.drive: 4, GearShifter.neutral: 2, GearShifter.park: 0, GearShifter.reverse: 1}

# What two real Ram HDs send besides their button message while openpilot steers, in Hz by bus and address (comma's test
# route truck with 0x23A and a truck with 0x23B send the same messages)
RAM_HD_RATES = {
  0: {0x102: 100, 0x108: 100, 0x10C: 50, 0x118: 100, 0x11C: 50, 0x120: 50, 0x140: 50, 0x158: 50, 0x170: 50, 0x1D0: 1, 0x220: 100, 0x221: 50,
      0x22F: 50, 0x2D0: 2, 0x318: 10, 0x334: 1},
  2: {0x1F4: 50, 0x1F5: 16.7, 0x271: 50, 0x275: 16.7, 0x276: 50},
}


def can_capnp(can_frames, nanos=0):
  msg = messaging.new_message("can", len(can_frames), logMonoTime=nanos)
  msg.can = [{"address": address, "dat": dat, "src": bus} for address, _, dat, bus in can_frames]

  return msg.to_bytes()


def drive(CI, gear, speed, angle=0., eps_fault=False, eps_steering=False, frames=300):
  packer = CANPacker(DBC[CI.CP.carFingerprint]["pt"])

  # By default, longer than the 2 s the car controller waits before it asks the EPS to steer again
  for _ in range(frames):
    CS = CI.update(car.CarControl.new_message().as_reader(), [can_capnp([
      packer.make_can_msg("EPS_3", 0, {"Activation_Status": 2 * eps_steering, "DASM_FAULT": eps_fault}),
      packer.make_can_msg("ESP_8", 0, {"Vehicle_Speed": speed * CV.MS_TO_KPH}),
      packer.make_can_msg("STEERING", 0, {"STEERING_ANGLE": angle}),
      packer.make_can_msg("Transmission_Status", 0, {"Gear_State": GEAR_STATES[gear]}),
    ])])

    _, can_sends = CI.apply(car.CarControl.new_message(actuators={"steer": 1.}, latActive=True).as_reader(), 0)

    for address, _, dat, _ in can_sends:
      if address == LKAS_COMMAND_ADDRESS:
        steering_requested = dat[3] & 7 == 2
        torque = ((dat[1] & 7) << 8 | dat[2]) - 1024

  return CS, steering_requested, torque


def ram_interface(candidate=CAR.RAM_1500_5TH_GEN, buttons_address=BUTTONS_ADDRESS, eps=NEWER_EPS):
  return CarInterface(ram_params(candidate, buttons_address, eps), CarController, CarState)


def ram_params(candidate=CAR.RAM_1500_5TH_GEN, buttons_address=BUTTONS_ADDRESS, eps=NEWER_EPS):
  fingerprint = gen_empty_fingerprint()
  fingerprint[0][buttons_address] = 3

  return CarInterface.get_params(candidate, fingerprint, [car.CarParams.CarFw(ecu="eps", fwVersion=eps)], False, False)


class TestChryslerParams:
  def test_ram_only(self):
    for candidate in CAR:
      CP = ram_params(candidate, BUTTONS_ALT_ADDRESS)

      assert bool(CP.flags & ChryslerFlags.RAM_1500_NEWER_EPS) == (candidate in RAM_DT), candidate
      assert bool(CP.flags & ChryslerFlags.RAM_HD_ALT_BUTTONS) == (candidate in RAM_HD), candidate

      if candidate not in RAM_DT:
        assert CP.carFingerprint == candidate


class TestRam1500Params:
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
    assert steer_max / torque_tune.latAccelFactor == pytest.approx(130.5, abs=0.2)
    assert steer_max * torque_tune.friction == pytest.approx(13.05, abs=0.2)


class TestRam1500Steering:
  def lateral_active(self, eps_steering):
    realfast_car_state = messaging.new_message("realfastCarState")
    realfast_car_state.realfastCarState.steeringAvailable = eps_steering

    controls = Controls(ram_interface())
    controls.active = True
    controls.sm.update_msgs(0., [realfast_car_state.as_reader()])

    CC, _ = controls.state_control(car.CarState(vEgo=5.).as_reader())

    return CC.latActive

  def test_lateral_active(self):
    assert self.lateral_active(True)
    assert not self.lateral_active(False)

  def test_low_speed_alert(self):
    # openpilot adds no car events in dashcam mode, which this setting turns on when it's off
    Params().put_bool("OpenpilotEnabledToggle", True)

    CI = ram_interface()

    card = Car(CI)

    controls = Controls(CI)
    controls.initialized = True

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
      CS, _, _ = drive(CI, gear, speed, eps_fault=eps_fault, eps_steering=eps_steering)
      CS.canValid = True  # drive() sends only some of the truck's messages

      card.state_publish(CS)

      controls.sm.update_msgs(0., [messaging.recv_one(sock)])
      controls.update_events(CS)

      alerts = controls.events.create_alerts([ET.WARNING], [controls.CP, CS, controls.sm, False, 300, 0])
      alert_texts = [alert.alert_text_1 for alert in alerts if alert.alert_type.startswith("belowSteerSpeed")]

      expected_texts = []
      if alert_speed is not None:
        expected_texts.append(f"Steer Assist Unavailable Below {alert_speed}")

      assert alert_texts == expected_texts, (gear, speed)
      assert controls.sm["realfastCarState"].steeringAvailable == eps_steering, (gear, speed)

  def test_older_eps(self):
    CI = ram_interface(eps=OLDER_EPS)

    card = Car(CI)

    sm = messaging.SubMaster(["realfastCarState"])

    for speed, alert, expected in ((4.1, False, True), (3.4, True, True), (2.4, True, False)):
      CS, steering_requested, _ = drive(CI, GearShifter.drive, speed)
      card.state_publish(CS)
      sm.update(0)

      assert (EventName.belowSteerSpeed in [event.name for event in CS.events]) == alert, speed
      assert steering_requested == expected, speed
      assert not sm.updated["realfastCarState"]

  def test_rearm_hold(self):
    CI = ram_interface()

    for speed, angle, frames, expected in (
      (14.6, 0., 300, True),
      (3., 501., 10, False),
      (14.6, 0., 150, False),
      (14.6, 0., 100, True),
    ):
      _, steering_requested, _ = drive(CI, GearShifter.drive, speed, angle=angle, frames=frames)

      assert steering_requested == expected, (speed, frames)

  def test_steering_request(self):
    CI = ram_interface()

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
      _, steering_requested, torque = drive(CI, gear, speed, angle=angle)

      assert steering_requested == expected, (gear, speed, angle)
      assert (torque > 0) == expected, (gear, speed, angle)


class TestRamHD:
  @parameterized.expand([(BUTTONS_ADDRESS, "CRUISE_BUTTONS"), (BUTTONS_ALT_ADDRESS, "CRUISE_BUTTONS_ALT")])
  def test_buttons(self, address, message):
    CI = ram_interface(CAR.RAM_HD_5TH_GEN, address)

    packer = CANPacker(DBC[CI.CP.carFingerprint]["pt"])

    can_frames = [packer.make_can_msg(message, 0, {"ACC_Distance_Dec": 1, "COUNTER": 5})]

    CS = CI.update(car.CarControl.new_message().as_reader(), [can_capnp(can_frames)])

    assert [event.type for event in CS.buttonEvents] == [car.CarState.ButtonEvent.Type.gapAdjustCruise]
    assert {BUTTONS_ADDRESS, BUTTONS_ALT_ADDRESS} & set(CI.cp.vl) == {address}

    for button, value in (("cancel", 0x01), ("resume", 0x10)):
      CC = car.CarControl.new_message(cruiseControl={button: True}).as_reader()

      # Longer than the 0.05 s between presses
      can_sends = [can_send for _ in range(10) for can_send in CI.apply(CC, 0)[1]]

      assert {(sent, dat[0], dat[1] >> 4, bus) for sent, _, dat, bus in can_sends if sent in (BUTTONS_ADDRESS, BUTTONS_ALT_ADDRESS)} == {(address, value, 6, 2)}

  @parameterized.expand([(BUTTONS_ADDRESS,), (BUTTONS_ALT_ADDRESS,)])
  def test_can_valid(self, address):
    CI = ram_interface(CAR.RAM_HD_5TH_GEN, address)

    packer = CANPacker(DBC[CI.CP.carFingerprint]["pt"])

    # The truck stops sending its buttons after 2 s
    for frame in range(250):
      can_frames = []
      for bus, rates in RAM_HD_RATES.items():
        can_frames += [packer.make_can_msg(message, bus, {}) for message, rate in rates.items() if frame % round(100 / rate) == 0]

      if frame < 200 and frame % 2 == 0:
        can_frames.append(packer.make_can_msg(address, 0, {}))

      CS = CI.update(car.CarControl.new_message().as_reader(), [can_capnp(can_frames, (frame + 1) * 10_000_000)])

      if frame == 199:
        assert CS.canValid

    assert not CS.canValid

  def test_low_speed_alert(self):
    CP = ram_params(CAR.RAM_HD_5TH_GEN)

    alert = below_steer_speed_alert(CP, car.CarState.new_message(), messaging.SubMaster(["realfastCarState"]), False, 0, None)

    assert alert.alert_text_1 == "Steer Assist Unavailable Below 36 mph"
