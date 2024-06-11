import pytest

import cereal.messaging as messaging

from panda import Panda
from parameterized import parameterized

from cereal import car, log
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car import car_helpers, gen_empty_fingerprint
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.docs import get_all_car_docs
from openpilot.selfdrive.car.docs_definitions import Column
from openpilot.selfdrive.car.gm import gmcan, interface
from openpilot.selfdrive.car.gm.carcontroller import CarController
from openpilot.selfdrive.car.gm.carstate import CarState
from openpilot.selfdrive.car.gm.fingerprints import FALLBACK_FINGERPRINTS, FINGERPRINTS, FW_VERSIONS
from openpilot.selfdrive.car.gm.interface import CarInterface
from openpilot.selfdrive.car.gm.radar_interface import RADAR_HEADER_MSG
from openpilot.selfdrive.car.gm.tests.test_gm import CAMERA_DIAGNOSTIC_ADDRESS, recognize
from openpilot.selfdrive.car.gm.values import ALT_ACCS, CAMERA_ACC_CAR, CAR, CC_ONLY_CAR, DBC, EV_CAR, GM_RX_OFFSET, MODIFIED_CARS, PEDAL_CAR, \
                                              SDGM_CAR, AccState, CanBus, CarControllerParams, CruiseButtons, Footnote, GMFlags, GMSafetyFlags
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda.tests.libpanda import libpanda_py

AEB_ADDRESS = 0x320
BUTTONS_ADDRESS = 0x1e1
FRICTION_BRAKE_ADDRESS = 0x315
LKA_STEERING_ADDRESS = 0x180
PEDAL_COMMAND_ADDRESS = 0x200
PEDAL_SENSOR_ADDRESS = 0x201

PT_DBC = DBC[CAR.CHEVROLET_BOLT_CC]["pt"]

START_FRAME = 1000

# Four button messages in a row from a 2020 Terrain or a 2017 Yukon XL, and the next one with SET or RES pressed.
# No log has a press of the distance button, so the second one is worked out. The third one's first message is from a press of SET
NO_ACC_BUTTONS = [
  (CAR.CHEVROLET_EQUINOX_CC, ("00000001001fcc", "000000010010ff", "000000010015ee", "00000001001add"), -1., "00000001003fac"),
  (CAR.CHEVROLET_EQUINOX_CC, ("000040010010fd", "000000010015ee", "00000001001add", "00000001001fcc"), -1., "000000010030df"),
  (CAR.CHEVROLET_SUBURBAN_CC, ("00000001013dae", "000000010212fd", "000000010317ec", "000000010018df"), 1., "00000001012dbe"),
]

ACC_YUKON_BOOT = {
  190: 6, 193: 8, 197: 8, 201: 8, 208: 8, 209: 7, 211: 2, 241: 6, 249: 8, 288: 5, 289: 8, 298: 8, 304: 1, 309: 8, 311: 8, 313: 8, 320: 3, 328: 1,
  352: 5, 381: 8, 384: 4, 386: 8, 388: 8, 413: 8, 451: 8, 452: 8, 453: 6, 455: 7, 460: 5, 463: 3, 479: 3, 481: 7, 485: 8, 489: 8, 497: 8, 500: 6,
  501: 8, 510: 8, 528: 5, 532: 6, 534: 2, 562: 8, 563: 5, 608: 8, 609: 6, 610: 6, 611: 6, 612: 8, 613: 8, 707: 8, 761: 7, 800: 6, 801: 8, 810: 8,
  840: 5, 842: 5, 844: 8, 848: 4, 977: 8, 1001: 8, 1017: 8, 1020: 8, 1217: 8, 1221: 5, 1233: 8, 1249: 8, 1265: 8, 1267: 1, 1280: 4, 1300: 8
}
NO_ACC_YUKON_XL_BOOT = {
  193: 8, 197: 8, 201: 8, 208: 8, 209: 7, 211: 2, 241: 6, 249: 8, 298: 8, 304: 1, 309: 8, 311: 8, 313: 8, 320: 3, 322: 7, 328: 1, 352: 5, 381: 6,
  384: 4, 386: 8, 388: 8, 413: 8, 451: 8, 452: 8, 453: 6, 455: 7, 460: 5, 463: 3, 479: 3, 481: 7, 485: 8, 489: 8, 493: 8, 497: 8, 500: 6, 501: 8,
  510: 8, 528: 5, 532: 6, 534: 2, 562: 8, 563: 5, 608: 8, 609: 6, 610: 6, 611: 6, 612: 8, 613: 8, 707: 8, 761: 7, 800: 6, 801: 8, 810: 8, 840: 5,
  842: 5, 844: 8, 848: 4, 977: 8, 1001: 8, 1017: 8, 1020: 8, 1217: 8, 1221: 5, 1233: 8, 1249: 8, 1265: 8, 1267: 1, 1280: 4, 1300: 8
}


def assert_pedal_command(messages, command):
  assert len(messages) == 1

  values = decode(messages[0])
  assert values["ENABLE"] == (command > 0.001)

  if command > 0.001:
    assert abs(values["GAS_COMMAND"] - command * 255.) < 0.07
    assert abs(values["GAS_COMMAND2"] - command * 255.) < 0.13


def button_presses(sent):
  return [(message[0], decode(message)["ACCButtons"]) for message in sent_to(sent, BUTTONS_ADDRESS)]


def cc_long_car(candidate=CAR.CHEVROLET_BOLT_CC):
  gm_car = GMCar(candidate, experimental_long=True)
  gm_car.CI.CC.frame = START_FRAME

  return gm_car


def decode(message):
  address, dat, bus = message[1:]

  parser = CANParser(PT_DBC, [(address, 0)], bus)
  parser.update_strings([can_list_to_can_capnp([[address, 0, dat, bus]])])

  return parser.vl[address]


def fingerprinted_car(bus_0):
  can = messaging.new_message("can", 1)
  can.can = [log.CanData(address=address, dat=bytes(length), src=CanBus.POWERTRAIN) for address, length in bus_0.items()]
  empty_can = messaging.new_message("can", 0)

  frames = iter([can])

  with pytest.MonkeyPatch.context() as patch:
    patch.setenv("SKIP_FW_QUERY", "1")
    patch.setattr(messaging, "drain_sock_raw", lambda logcan: None)
    patch.setattr(car_helpers, "get_one_can", lambda logcan: next(frames, empty_can))

    car_fingerprint, *_ = car_helpers.fingerprint(None, None, 1)

  return car_fingerprint


def gm_params(candidate, experimental_long=False, pedal=False):
  fingerprint = gen_empty_fingerprint()

  if pedal:
    # A pedal goes with the camera harness, whose camera sends a 4-byte 0x180 on bus 2
    fingerprint[CanBus.CAMERA][LKA_STEERING_ADDRESS] = 4
    fingerprint[CanBus.POWERTRAIN][PEDAL_SENSOR_ADDRESS] = 6

  return CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=experimental_long)


def held_car(candidate, pedal=True):
  gm_car = GMCar(candidate, experimental_long=True, pedal=pedal)
  gm_car.CI.CC.frame = START_FRAME
  gm_car.set_signals("AcceleratorPedal2", CruiseState=AccState.STANDSTILL)

  return gm_car


def pedal_car():
  gm_car = GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True)
  gm_car.CI.CC.frame = START_FRAME

  return gm_car


def sent_to(sent, address):
  return [message for message in sent if message[1] == address]


class GMCar:
  def __init__(self, candidate, experimental_long=False, pedal=False):
    self.pedal_counter = 0

    self.v_ego = 0.

    self.signals = {}

    self.actuators = None
    self.CC_prev = car.CarControl.new_message()

    self.packer = CANPacker(PT_DBC)

    self.CP = gm_params(candidate, experimental_long, pedal=pedal)

    self.CI = CarInterface(self.CP, CarController, CarState)

    # FrogPilot variables

    self.read()

  def bus_frames(self):
    frames = []
    for parser, bus in ((self.CI.cp, CanBus.POWERTRAIN), (self.CI.cp_cam, CanBus.CAMERA)):
      # A car without a camera sends nothing on bus 2
      if bus == CanBus.CAMERA and self.CP.flags & GMFlags.NO_CAMERA:
        continue

      for name in parser.vl:
        if isinstance(name, str):
          values = self.signals.get(name, {})

          if name == "GAS_SENSOR":
            values = {**values, "COUNTER_PEDAL": self.pedal_counter % 16}
            self.pedal_counter += 1

          frames.append(self.packer.make_can_msg(name, bus, values))

    return frames

  def control(self, accel=0., cancel=False, enabled=False, long_active=False, resume=False):
    CC = car.CarControl.new_message()
    CC.cruiseControl.cancel = cancel
    CC.cruiseControl.resume = resume
    CC.enabled = enabled
    CC.longActive = long_active

    CC.actuators.accel = accel

    # FrogPilot variables

    frame = self.CI.CC.frame
    self.actuators, sends = self.CI.apply(CC.as_reader(), 0)
    self.CC_prev = CC

    return [(frame, address, dat, bus) for address, _, dat, bus in sends]

  def press(self, frames, accel):
    return button_presses(self.run(frames, accel=accel, enabled=True, long_active=True))

  def read(self):
    wheel_speed = self.v_ego * CV.MS_TO_KPH
    self.set_signals("EBCMWheelSpdFront", FLWheelSpd=wheel_speed, FRWheelSpd=wheel_speed)
    self.set_signals("EBCMWheelSpdRear", RLWheelSpd=wheel_speed, RRWheelSpd=wheel_speed)

    CS = self.CI.update(self.CC_prev, [can_list_to_can_capnp(self.bus_frames())])
    CS.vEgo = self.v_ego
    CS.vEgoRaw = self.v_ego

    self.CI.CS.out = CS

    return CS

  def run(self, frames, **controls):
    sent = []
    for _ in range(frames):
      self.read()

      sent += self.control(**controls)

    return sent

  def set_cruise(self, speed_mph, set_mph):
    self.set_cruise_kph(speed_mph * CV.MPH_TO_KPH, set_mph * CV.MPH_TO_KPH)

  def set_cruise_kph(self, speed_kph, set_kph):
    self.v_ego = speed_kph * CV.KPH_TO_MS
    self.set_signals("ECMCruiseControl", CruiseSetSpeed=set_kph)
    self.set_signals("ECMEngineStatus", CruiseActive=1)

  def set_signals(self, message, **signals):
    self.signals.setdefault(message, {}).update(signals)


class TestGMCarSetup:
  def test_acc_car(self):
    CP = gm_params(CAR.CHEVROLET_BOLT_EUV, experimental_long=True)

    assert CP.carFingerprint == CAR.CHEVROLET_BOLT_EUV
    assert CP.safetyConfigs[0].safetyParam == GMSafetyFlags.EV.value | Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_HW_CAM_LONG

  @parameterized.expand([
    (CAR.CADILLAC_CT6_CC, False, True, Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_NO_ACC),
    (CAR.CHEVROLET_BOLT_CC, True, False, GMSafetyFlags.EV.value | Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_HW_CAM_LONG | Panda.FLAG_GM_NO_ACC),
    (CAR.CHEVROLET_EQUINOX_CC, False, False, Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_NO_ACC),
    (CAR.CHEVROLET_SUBURBAN_CC, False, False, Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_NO_ACC | Panda.FLAG_GM_NO_ACC_PCM_CRUISE),

    # FrogPilot variables
    (CAR.CHEVROLET_VOLT_CC, False, True, GMSafetyFlags.EV.value | Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_NO_ACC),
  ])
  def test_no_acc_release(self, candidate, cc_long, dashcam_only, safety_param):
    Params().put_bool("IsReleaseBranch", True)

    CP = gm_params(candidate, experimental_long=True)

    assert CP.dashcamOnly == dashcam_only
    assert bool(CP.flags & GMFlags.CC_LONG) == cc_long
    assert CP.openpilotLongitudinalControl == cc_long
    assert CP.pcmCruise
    assert CP.safetyConfigs[0].safetyParam == safety_param

  def test_no_acc_test_build(self):
    for candidate in CC_ONLY_CAR:
      CP = gm_params(candidate, experimental_long=True)

      assert CP.flags & GMFlags.CC_LONG, candidate
      assert CP.openpilotLongitudinalControl, candidate
      assert CP.safetyConfigs[0].safetyParam & Panda.FLAG_GM_HW_CAM_LONG, candidate
      assert not CP.dashcamOnly, candidate

  def test_pedal_car(self):
    CP = gm_params(CAR.CHEVROLET_BOLT_CC, experimental_long=True, pedal=True)

    assert not CP.experimentalLongitudinalAvailable
    assert CP.autoResumeSng
    assert CP.openpilotLongitudinalControl
    assert not CP.pcmCruise

    assert CP.flags == GMFlags.HAS_PEDAL.value | GMFlags.PEDAL_LONG.value

    assert CP.minEnableSpeed < 0.

    assert CP.safetyConfigs[0].safetyParam == GMSafetyFlags.EV.value | Panda.FLAG_GM_GAS_INTERCEPTOR | Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_NO_ACC

  def test_sdgm_car(self):
    assert not gm_params(CAR.CADILLAC_XT4, experimental_long=True).openpilotLongitudinalControl

  def test_steering(self):
    gm_car = GMCar(CAR.CHEVROLET_BOLT_CC)

    assert gm_car.CP.lateralTuning.which == "torque"
    assert gm_car.CI.torque_from_lateral_accel() != gm_car.CI.torque_from_lateral_accel_linear

  def test_volt_engage_speed(self):
    assert gm_params(CAR.CHEVROLET_VOLT).minEnableSpeed < 0.

    Params().put_bool("IsReleaseBranch", True)

    assert gm_params(CAR.CHEVROLET_VOLT).minEnableSpeed > 0.


class TestGMCCLongButtons:
  def test_acc_car(self):
    gm_car = GMCar(CAR.CHEVROLET_BOLT_EUV, experimental_long=True)
    gm_car.CI.CC.frame = START_FRAME
    gm_car.set_signals("AcceleratorPedal2", CruiseState=AccState.ACTIVE)

    sent = gm_car.run(8, accel=-1., enabled=True, long_active=True) + gm_car.run(20, cancel=True)

    assert not sent_to(sent, BUTTONS_ADDRESS)

  @parameterized.expand([
    (-1., 24.99, 24.3, [CruiseButtons.CANCEL]),
    (-1., 25.01, 24., []),
    (-0.4472, 24.5, 24., [CruiseButtons.CANCEL]),
    (-0.4469, 24.5, 24., []),
    (0.5, 24.5, 24., [CruiseButtons.RES_ACCEL]),
    (-1., 23.99, 26., [CruiseButtons.CANCEL]),
    (-1., 24.01, 26., [CruiseButtons.DECEL_SET]),
  ])
  def test_at_floor(self, accel, speed, set_speed, presses):
    gm_car = cc_long_car()
    gm_car.set_cruise(speed, set_speed)

    assert [button for _, button in gm_car.press(1, accel)] == presses

  @parameterized.expand([
    (CAR.CHEVROLET_EQUINOX_CC, -0.2501, [CruiseButtons.CANCEL]),
    (CAR.CHEVROLET_EQUINOX_CC, -0.2499, []),
    (CAR.CHEVROLET_VOLT_CC, -0.2501, [CruiseButtons.CANCEL]),
  ])
  def test_at_floor_gentle(self, candidate, accel, presses):
    gm_car = cc_long_car(candidate)
    gm_car.set_cruise(24.5, 24.)

    assert [button for _, button in gm_car.press(1, accel)] == presses

  # The press that turns openpilot on counts too
  def test_driver_press(self):
    gm_car = cc_long_car()
    gm_car.set_cruise(60., 60.)
    gm_car.set_signals("ASCMSteeringButton", ACCButtons=CruiseButtons.RES_ACCEL)
    gm_car.run(8)

    gm_car.set_signals("ASCMSteeringButton", ACCButtons=CruiseButtons.UNPRESS)

    assert gm_car.press(24, -3.) == [(START_FRAME + 28, CruiseButtons.DECEL_SET)]

  # At its lowest set speed in mph, but not in km/h
  def test_kph(self):
    gm_car = cc_long_car()
    gm_car.set_cruise_kph(40.1, 39.)

    assert gm_car.press(1, -1.) == []

  def test_long_inactive(self):
    gm_car = cc_long_car()
    gm_car.set_cruise(60., 60.)

    assert not button_presses(gm_car.run(8, accel=-1., enabled=True))

  @parameterized.expand([
    (-1., 56.99, CruiseButtons.DECEL_SET, 24),
    (-1., 57.01, CruiseButtons.DECEL_SET, 48),
    (-1., 60., CruiseButtons.DECEL_SET, 48),
    (-3., 60., CruiseButtons.DECEL_SET, 24),
    (1., 60., CruiseButtons.RES_ACCEL, 48),
    (1., 63.01, CruiseButtons.RES_ACCEL, 24),
  ])
  def test_press_period(self, accel, speed, button, period):
    gm_car = cc_long_car()
    gm_car.set_cruise(speed, 60.)

    assert gm_car.press(52, accel)[:2] == [(START_FRAME, button), (START_FRAME + period, button)]

  @parameterized.expand([
    (-0.3, 39.5, 40., [(START_FRAME, CruiseButtons.DECEL_SET), (START_FRAME + 96, CruiseButtons.DECEL_SET)]),
    (0.3, 100., 100., [(START_FRAME, CruiseButtons.RES_ACCEL), (START_FRAME + 96, CruiseButtons.RES_ACCEL)]),
  ])
  def test_press_period_kph(self, accel, speed, set_speed, presses):
    gm_car = cc_long_car()
    gm_car.set_cruise_kph(speed, set_speed)

    assert gm_car.press(100, accel)[:2] == presses

  def test_repeat_cancel(self):
    gm_car = cc_long_car()
    gm_car.set_cruise(24.5, 24.)

    assert gm_car.press(12, -1.) == [(START_FRAME, CruiseButtons.CANCEL), (START_FRAME + 8, CruiseButtons.CANCEL)]


class TestGMCCLongCancel:
  def test_cruise_off(self):
    gm_car = cc_long_car()
    gm_car.set_cruise(60., 60.)
    gm_car.run(8, enabled=True, long_active=True)

    gm_car.set_signals("ECMEngineStatus", CruiseActive=0)

    assert not gm_car.press(24, 1.)

    gm_car.set_signals("ECMEngineStatus", CruiseActive=1)

    assert not button_presses(gm_car.run(20, cancel=True))

  def test_disengage(self):
    gm_car = cc_long_car()
    gm_car.set_cruise(60., 60.)
    gm_car.set_signals("ASCMSteeringButton", RollingCounter=3)

    assert not button_presses(gm_car.run(5, enabled=True, long_active=True))

    messages = sent_to(gm_car.run(6, cancel=True), BUTTONS_ADDRESS)

    address, _, dat, bus = gmcan.create_buttons(gm_car.packer, CanBus.POWERTRAIN, 0, CruiseButtons.CANCEL)
    assert messages == [(START_FRAME + offset, address, dat, bus) for offset in (5, 10)]

  def test_held_button(self):
    gm_car = cc_long_car()
    gm_car.set_cruise(60., 60.)
    gm_car.set_signals("ASCMSteeringButton", ACCButtons=CruiseButtons.DECEL_SET)
    gm_car.run(5, enabled=True, long_active=True)

    assert button_presses(gm_car.run(10, cancel=True)) == [(START_FRAME + offset, CruiseButtons.CANCEL) for offset in (9, 14)]


class TestGMFallbackFingerprints:
  def test_camera_version(self, mocker):
    # the Equinox with ACC can have the same camera
    messages = FALLBACK_FINGERPRINTS[CAR.CHEVROLET_EQUINOX_CC][0]

    assert recognize(mocker, None, messages, FW_VERSIONS[CAR.CHEVROLET_EQUINOX]) == CAR.CHEVROLET_EQUINOX_CC

    # without ACC and not on our list, by the lengths newer ones send
    assert recognize(mocker, None, {**messages, 304: 3, 320: 4}, FW_VERSIONS[CAR.CHEVROLET_EQUINOX]) is None

  @parameterized.expand(FALLBACK_FINGERPRINTS.items())
  def test_can_fingerprints(self, car_model, fingerprints):
    assert fingerprints

    if car_model in {CAR.CHEVROLET_TRAX, *CC_ONLY_CAR}:
      pedal_car_model = car_model
    else:
      pedal_car_model = None

    for index, finger in enumerate(fingerprints):
      without_pedal = {address: length for address, length in finger.items() if address != PEDAL_SENSOR_ADDRESS}

      assert fingerprinted_car(without_pedal) == car_model, index
      assert fingerprinted_car({**without_pedal, PEDAL_SENSOR_ADDRESS: 6}) == pedal_car_model, index

  def test_every_car(self):
    assert set(FALLBACK_FINGERPRINTS) == {CAR.CADILLAC_ESCALADE_ESV_2016_CAD, CAR.CHEVROLET_TRAX, *CC_ONLY_CAR}

  def test_ignored_messages(self):
    bus_0 = {**FALLBACK_FINGERPRINTS[CAR.CHEVROLET_EQUINOX_CC][0], 1880: 8, 0x7df: 8, 0x7e0: 8, 0x7e8: 8, 0x800: 8, 0x18daf110: 8}

    assert fingerprinted_car(bus_0) == CAR.CHEVROLET_EQUINOX_CC

  @parameterized.expand([(CAR.CHEVROLET_SUBURBAN_CC, NO_ACC_YUKON_XL_BOOT), (CAR.GMC_YUKON, ACC_YUKON_BOOT)])
  def test_k2_boots(self, car_model, bus_0):
    assert fingerprinted_car(bus_0) == car_model

  def test_late_radar(self):
    # comma's Escalade ESV is recognized by its radar bus alone, however well its main bus fits the Canadian one's list
    frames = [messaging.new_message("can", 0) for _ in range(152)]
    for frame, bus, finger in (
      (0, CanBus.POWERTRAIN, FALLBACK_FINGERPRINTS[CAR.CADILLAC_ESCALADE_ESV_2016_CAD][0]),
      (151, CanBus.OBSTACLE, FINGERPRINTS[CAR.CADILLAC_ESCALADE_ESV][0]),
    ):
      frames[frame].can = [log.CanData.new_message(address=address, dat=bytes(length), src=bus) for address, length in finger.items()]

    assert car_helpers.can_fingerprint(iter(frames).__next__)[0] == CAR.CADILLAC_ESCALADE_ESV

  def test_no_match(self):
    assert fingerprinted_car({**FALLBACK_FINGERPRINTS[CAR.CHEVROLET_EQUINOX_CC][0], 0x7ff: 8}) is None

  def test_spanning_lists(self):
    bus_0 = {**FALLBACK_FINGERPRINTS[CAR.CHEVROLET_BOLT_2018][1], 368: 3}

    assert fingerprinted_car(bus_0) == CAR.CHEVROLET_BOLT_2018


class TestGMModifiedCars:
  def test_every_car(self):
    stock_cars = (CAMERA_ACC_CAR - ALT_ACCS - CC_ONLY_CAR - set(MODIFIED_CARS.values())) | {CAR.CADILLAC_XT4, CAR.CHEVROLET_VOLT}

    assert set(MODIFIED_CARS) == stock_cars

  def test_same_lists(self):
    for stock, modified in MODIFIED_CARS.items():
      for cars in (CAMERA_ACC_CAR, EV_CAR, interface.NON_LINEAR_TORQUE_PARAMS, SDGM_CAR):
        assert (modified in cars) == (stock in cars), modified


class TestGMNoACCButtons:
  @parameterized.expand(NO_ACC_BUTTONS)
  def test_own_messages(self, candidate, before, accel, message):
    gm_car = cc_long_car(candidate)
    gm_car.set_cruise(60., 60.)
    gm_car.set_signals("AcceleratorPedal2", CruiseState=AccState.ACTIVE)

    for own_message in before:
      gm_car.set_signals("ASCMSteeringButton", **decode((None, BUTTONS_ADDRESS, bytes.fromhex(own_message), CanBus.POWERTRAIN)))
      gm_car.read()

      # The car sends its message in about a third of openpilot's frames
      gm_car.CI.update(gm_car.CC_prev, [])

    sent = gm_car.control(accel=accel, enabled=True, long_active=True)

    assert sent_to(sent, BUTTONS_ADDRESS) == [(START_FRAME, BUTTONS_ADDRESS, bytes.fromhex(message), CanBus.POWERTRAIN)]


class TestGMNoACCCarState:
  def test_acc_car(self):
    gm_car = GMCar(CAR.CHEVROLET_BOLT_EUV)
    gm_car.set_signals("ASCMActiveCruiseControlStatus", ACCCruiseState=1, ACCSpeedSetpoint=100.)

    CS = gm_car.read()

    assert CS.cruiseState.nonAdaptive
    assert CS.cruiseState.speed == pytest.approx(100. * CV.KPH_TO_MS, abs=1e-4)

  @parameterized.expand([
    (CAR.CHEVROLET_BOLT_CC, "AcceleratorPedal2", {"CruiseState": AccState.FAULTED}, False),
    (CAR.CHEVROLET_BOLT_EUV, "AcceleratorPedal2", {"CruiseState": AccState.FAULTED}, True),
    (CAR.CHEVROLET_BOLT_EUV, "EBCMFrictionBrakeStatus", {"FrictionBrakeUnavailable": 1}, True),
    (CAR.CHEVROLET_SUBURBAN_CC, "AcceleratorPedal2", {"CruiseState": AccState.FAULTED}, True),
    (CAR.CHEVROLET_SUBURBAN_CC, "EBCMFrictionBrakeStatus", {"FrictionBrakeUnavailable": 1}, False),
  ])
  def test_acc_fault(self, candidate, message, signals, faulted):
    gm_car = GMCar(candidate)
    gm_car.set_signals(message, **signals)

    assert gm_car.read().accFaulted == faulted

  @parameterized.expand([(CAR.CHEVROLET_BOLT_CC, True), (CAR.CHEVROLET_SUBURBAN_CC, False), (CAR.GMC_YUKON, False)])
  def test_cruise_state(self, candidate, ecm_cruise):
    gm_car = GMCar(candidate)
    gm_car.set_signals("AcceleratorPedal2", CruiseState=AccState.OFF)
    gm_car.set_signals("ECMCruiseControl", CruiseSetSpeed=100.)
    gm_car.set_signals("ECMEngineStatus", CruiseActive=1)

    CS = gm_car.read()

    assert CS.cruiseState.enabled == ecm_cruise
    assert CS.cruiseState.speed == pytest.approx(100. * CV.KPH_TO_MS, abs=1e-4)


class TestGMNoACCDocs:
  @parameterized.expand([(CAR.CHEVROLET_BOLT_CC, "openpilot available"), (CAR.CHEVROLET_EQUINOX_CC, "None")])
  def test_car_list(self, candidate, longitudinal):
    car_docs = next(car_docs for car_docs in get_all_car_docs() if car_docs.car_fingerprint == candidate)

    assert Footnote.NO_ACC in car_docs.footnotes
    assert car_docs.row[Column.LONGITUDINAL] == longitudinal


class TestGMNoACCFingerprints:
  @parameterized.expand([*((car_model, False, FALLBACK_FINGERPRINTS[car_model]) for car_model in sorted(CC_ONLY_CAR)),
                         (CAR.CHEVROLET_SUBURBAN_CC, False, (NO_ACC_YUKON_XL_BOOT,)),
                         *((car_model, True, FALLBACK_FINGERPRINTS[car_model]) for car_model in sorted(PEDAL_CAR))])
  def test_can_valid(self, candidate, pedal, fingerprints):
    packer = CANPacker(PT_DBC)

    for index, finger in enumerate(fingerprints):
      frames = [[address, 0, bytes(length), CanBus.POWERTRAIN] for address, length in finger.items() if address != PEDAL_SENSOR_ADDRESS]
      frames += [[address, 0, bytes(finger[address]), CanBus.CAMERA] for address in (AEB_ADDRESS, LKA_STEERING_ADDRESS)]

      CI = CarInterface(gm_params(candidate, pedal=pedal), CarController, CarState)

      for counter in range(5):
        gas_sensor = packer.make_can_msg("GAS_SENSOR", CanBus.POWERTRAIN, {"COUNTER_PEDAL": counter})

        CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([*frames, gas_sensor])])

      assert CS.canValid, index


# The list only holds cars a drive has shown to run without a camera, so these tests put every car on it
class TestGMNoCamera:
  @pytest.fixture(autouse=True)
  def allow_cars(self, monkeypatch):
    monkeypatch.setattr(interface, "NO_CAMERA_CAR", set(CAR))

  def test_can_valid(self):
    # The pedal's fingerprint has traffic on bus 0 and no AEBCmd on bus 2
    gm_car = GMCar(CAR.CHEVROLET_BOLT_EUV, pedal=True)

    for _ in range(5):
      CS = gm_car.read()

    assert gm_car.CP.flags & GMFlags.NO_CAMERA
    assert CS.canValid

  @parameterized.expand([
    (CAR.CHEVROLET_BOLT_CC, {}, {}, False),  # an empty fingerprint, as the docs use
    (CAR.CHEVROLET_BOLT_CC, {BUTTONS_ADDRESS: 8}, {}, True),
    (CAR.CHEVROLET_BOLT_CC, {BUTTONS_ADDRESS: 8}, {AEB_ADDRESS: 6}, False),
    (CAR.CHEVROLET_VOLT, {BUTTONS_ADDRESS: 8}, {}, False),  # an ASCM car, wired through the gateway
    (CAR.CHEVROLET_VOLT_2019, {BUTTONS_ADDRESS: 8}, {}, False),  # SDGM, whose camera sends no AEBCmd
  ])
  def test_detection(self, candidate, bus_0, bus_2, no_camera):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.CAMERA] = bus_2
    fingerprint[CanBus.POWERTRAIN] = bus_0

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=False)

    assert bool(CP.flags & GMFlags.NO_CAMERA) == no_camera

  def test_with_camera(self):
    # Without a pedal, gm_params leaves bus 0 empty, so the car isn't taken for one without a camera
    gm_car = GMCar(CAR.CHEVROLET_BOLT_EUV)
    gm_car.set_signals("AEBCmd", AEBCmdActive=1)
    gm_car.set_signals("ASCMLKASteeringCmd", RollingCounter=3)

    CS = gm_car.read()

    assert not gm_car.CP.flags & GMFlags.NO_CAMERA
    assert gm_car.CI.CS.cam_lka_steering_cmd_counter == 3
    assert CS.stockAeb


class TestGMPanda:
  @parameterized.expand([(False, False), (False, True), (True, False)])
  def test_commands_allowed(self, experimental_long, pedal):
    gm_car = GMCar(CAR.CHEVROLET_BOLT_CC, experimental_long, pedal)
    gm_car.set_cruise(60., 60.)

    safety = libpanda_py.libpanda
    safety.set_safety_hooks(gm_car.CP.safetyConfigs[0].safetyModel.raw, gm_car.CP.safetyConfigs[0].safetyParam)
    safety.set_cruise_engaged_prev(True)

    for controls in ({"accel": -3., "enabled": True, "long_active": True}, {"accel": 1., "enabled": True, "long_active": True}, {"cancel": True}):
      safety.set_controls_allowed("enabled" in controls)

      for _, address, dat, bus in gm_car.run(100, **controls):
        assert safety.safety_tx_hook(libpanda_py.make_CANPacket(address, bus, dat)), (controls, hex(address))


class TestGMPedal:
  def test_acc_car_release(self):
    Params().put_bool("IsReleaseBranch", True)

    gm_car = GMCar(CAR.CHEVROLET_BOLT_EUV, experimental_long=True, pedal=True)
    gm_car.CI.CC.frame = START_FRAME
    gm_car.set_signals("AcceleratorPedal2", AcceleratorPedal2=1)

    assert gm_car.read().gasPressed

    assert not sent_to(gm_car.run(8, accel=1., enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS)

  # OPGM's pedal: what holds each speed plus 0.6 for each m/s^2, held between no gas and 65%
  @parameterized.expand([
    (-4., 25., 0.),
    (-0.3, 6., 0.06),
    (0., 0., 0.1),
    (0., 4., 0.19667),
    (0., 35., 0.24),
    (0.5, 1.5, 0.4375),
    (0.68, 20., 0.648),
    (1., 10., 0.65),
  ])
  def test_command(self, accel, v_ego, command):
    gm_car = pedal_car()
    gm_car.v_ego = v_ego

    assert_pedal_command(sent_to(gm_car.run(1, accel=accel, enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS), command)

  @parameterized.expand([(551, False), (552, True)])
  def test_gas_pressed(self, gas2, pressed):
    gm_car = pedal_car()
    gm_car.set_signals("AcceleratorPedal2", AcceleratorPedal2=255)
    gm_car.set_signals("GAS_SENSOR", INTERCEPTOR_GAS=550, INTERCEPTOR_GAS2=gas2)

    assert gm_car.read().gasPressed == pressed

  def test_hold_cruise_off(self):
    gm_car = pedal_car()
    gm_car.set_cruise(60., 60.)
    gm_car.set_signals("ASCMSteeringButton", ACCButtons=CruiseButtons.DECEL_SET)

    assert button_presses(gm_car.run(1, cancel=True, enabled=True, long_active=True)) == [(START_FRAME, CruiseButtons.CANCEL)]

  @parameterized.expand([
    ({"long_active": False}, {}),
    ({}, {"EBCMRegenPaddle": {"RegenPaddle": 1}}),
    ({}, {"ECMEngineStatus": {"BrakePressed": 1}}),
  ])
  def test_no_gas(self, controls, signals):
    gm_car = pedal_car()
    gm_car.v_ego = 20.

    for message, values in signals.items():
      gm_car.set_signals(message, **values)

    assert_pedal_command(sent_to(gm_car.run(1, **{"accel": 1., "enabled": True, "long_active": True, **controls}), PEDAL_COMMAND_ADDRESS), 0.)

  def test_rate_and_counter(self):
    messages = sent_to(pedal_car().run(72), PEDAL_COMMAND_ADDRESS)

    assert [message[0] for message in messages] == list(range(START_FRAME, START_FRAME + 72, 4))

    for message in messages:
      assert decode(message)["COUNTER_PEDAL"] == message[0] // 4 % 16, message[0]


class TestGMPedalStandstill:
  def test_acc_commands(self):
    commands = []
    for pedal in (False, True):
      gm_car = held_car(CAR.CHEVROLET_BOLT_EUV, pedal)

      sent = gm_car.run(20, accel=-1., enabled=True, long_active=True, resume=True) + gm_car.run(20, accel=1., enabled=True, long_active=True, resume=True)

      commands.append([message for message in sent if message[1] != PEDAL_COMMAND_ADDRESS])

    stock_commands, pedal_commands = commands

    assert sent_to(stock_commands, FRICTION_BRAKE_ADDRESS)
    assert pedal_commands == stock_commands

  def test_car_params(self):
    assert gm_params(CAR.CHEVROLET_BOLT_EUV, pedal=True).to_dict() == gm_params(CAR.CHEVROLET_BOLT_EUV_MODIFIED).to_dict()

    expected = gm_params(CAR.CHEVROLET_BOLT_EUV_MODIFIED, experimental_long=True)
    expected.autoResumeSng = True
    expected.flags |= GMFlags.HAS_PEDAL.value
    expected.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_GAS_INTERCEPTOR

    assert gm_params(CAR.CHEVROLET_BOLT_EUV, experimental_long=True, pedal=True).to_dict() == expected.to_dict()

  @parameterized.expand([
    ({"resume": False}, {}),
    ({"long_active": False}, {}),
    ({}, {"AcceleratorPedal2": {"CruiseState": AccState.ACTIVE}}),
    ({}, {"EBCMRegenPaddle": {"RegenPaddle": 1}}),
    ({}, {"ECMEngineStatus": {"BrakePressed": 1}}),

    # FrogPilot variables
    ({}, {"GAS_SENSOR": {"STATE": 1}}),
  ])
  def test_no_tap(self, controls, signals):
    gm_car = held_car(CAR.CHEVROLET_BOLT_EUV)

    for message, values in signals.items():
      gm_car.set_signals(message, **values)

    sent = gm_car.run(1, **{"accel": 1., "enabled": True, "long_active": True, "resume": True, **controls})

    assert_pedal_command(sent_to(sent, PEDAL_COMMAND_ADDRESS), 0.)

  def test_release(self):
    for candidate in (CAR.CHEVROLET_BOLT_EUV, CAR.CHEVROLET_EQUINOX, CAR.CHEVROLET_SILVERADO, CAR.CHEVROLET_TRAILBLAZER, CAR.CHEVROLET_TRAX,
                      CAR.CHEVROLET_VOLT):
      for is_release in (False, True):
        Params().put_bool("IsReleaseBranch", is_release)

        CP = gm_params(candidate, experimental_long=True, pedal=True)

        assert CP.carFingerprint == f"{candidate}_MODIFIED", (candidate, is_release)
        assert bool(CP.flags & GMFlags.HAS_PEDAL) != is_release, (candidate, is_release)

        assert vars(CarControllerParams(CP)) == vars(CarControllerParams(gm_params(candidate, experimental_long=True))), (candidate, is_release)

  def test_steering(self):
    modified_car = GMCar(CAR.CHEVROLET_BOLT_EUV_MODIFIED)
    stock_car = GMCar(CAR.CHEVROLET_BOLT_EUV)

    assert modified_car.CP.lateralTuning.to_dict() == stock_car.CP.lateralTuning.to_dict()
    assert modified_car.CP.steerActuatorDelay == stock_car.CP.steerActuatorDelay

    modified_torque = modified_car.CI.torque_from_lateral_accel()(1., modified_car.CP.lateralTuning.torque)
    stock_torque = stock_car.CI.torque_from_lateral_accel()(1., stock_car.CP.lateralTuning.torque)

    assert modified_torque == stock_torque

  @parameterized.expand([(CAR.CHEVROLET_BOLT_EUV, 747, 375), (CAR.CHEVROLET_VOLT, 411, 804)])
  def test_tap(self, candidate, gas, gas2):
    gm_car = held_car(candidate)

    (message,) = sent_to(gm_car.run(1, accel=-1., enabled=True, long_active=True, resume=True), PEDAL_COMMAND_ADDRESS)

    assert (int.from_bytes(message[2][:2], "big"), int.from_bytes(message[2][2:4], "big")) == (gas, gas2)
    assert decode(message)["ENABLE"]


class TestGMRenamedCar:
  @parameterized.expand([
    (CAR.CHEVROLET_BOLT_EUV, True, True),
    (CAR.CHEVROLET_BOLT_EUV_MODIFIED, False, True),
    (CAR.CHEVROLET_SILVERADO, True, False),
  ])
  def test_previous_car(self, previous_car, pedal, same_car):
    params = Params()
    params.put("CarParamsPersistent", gm_params(previous_car).to_bytes())

    gm_car = GMCar(CAR.CHEVROLET_BOLT_EUV, pedal=pedal)
    Car(gm_car.CI)

    with car.CarParams.from_bytes(params.get("CarParamsPrevRoute")) as previous_CP:
      assert (previous_CP.carFingerprint == gm_car.CP.carFingerprint) == same_car


# With openpilot only steering
class TestGMStockCancel:
  @parameterized.expand([(CAR.CHEVROLET_BOLT_CC, CanBus.POWERTRAIN, 0), (CAR.CHEVROLET_BOLT_EUV, CanBus.CAMERA, 3)])
  def test_delayed_cancel(self, candidate, bus, counter):
    gm_car = GMCar(candidate)
    gm_car.CI.CC.frame = START_FRAME
    gm_car.set_cruise(60., 60.)
    gm_car.set_signals("ASCMSteeringButton", RollingCounter=3)
    gm_car.run(20, enabled=True)

    messages = sent_to(gm_car.run(16, cancel=True), BUTTONS_ADDRESS)

    address, _, dat, _ = gmcan.create_buttons(gm_car.packer, bus, counter, CruiseButtons.CANCEL)
    assert messages == [(START_FRAME + offset, address, dat, bus) for offset in (30, 35)]

    assert not button_presses(gm_car.run(6))


class TestGMStockFingerprints:
  @parameterized.expand(FINGERPRINTS.items())
  def test_without_camera_diagnostics(self, car_model, fingerprints):
    if car_model in {CAR.GMC_YUKON, *MODIFIED_CARS}:
      pedal_car_model = car_model
    else:
      pedal_car_model = None

    silent_addresses = (CAMERA_DIAGNOSTIC_ADDRESS, CAMERA_DIAGNOSTIC_ADDRESS + GM_RX_OFFSET, PEDAL_SENSOR_ADDRESS)

    for index, finger in enumerate(fingerprints):
      bus_0 = {address: length for address, length in finger.items() if address not in silent_addresses}

      assert fingerprinted_car(bus_0) == car_model, index
      assert fingerprinted_car({**bus_0, PEDAL_SENSOR_ADDRESS: 6}) == pedal_car_model, index


class TestGMVoltPedal:
  @parameterized.expand([(7, 1, False), (8, 0, True)])
  def test_brake_pressed(self, position, ecm_brake, pressed):
    gm_car = GMCar(CAR.CHEVROLET_VOLT, pedal=True)
    gm_car.set_signals("EBCMBrakePedalPosition", BrakePedalPosition=position)
    gm_car.set_signals("ECMEngineStatus", BrakePressed=ecm_brake)

    assert gm_car.read().brakePressed == pressed

  def test_brake_pressed_unused_pedal(self):
    gm_car = GMCar(CAR.CHEVROLET_VOLT_MODIFIED)
    gm_car.set_signals("ECMAcceleratorPos", BrakePedalPos=8)

    assert gm_car.read().brakePressed

  def test_car_params(self):
    expected = gm_params(CAR.CHEVROLET_VOLT_MODIFIED)
    expected.autoResumeSng = True
    expected.dashcamOnly = False
    expected.flags |= GMFlags.HAS_PEDAL.value
    expected.minEnableSpeed = -1.
    expected.networkLocation = car.CarParams.NetworkLocation.fwdCamera
    expected.safetyConfigs[0].safetyParam |= Panda.FLAG_GM_GAS_INTERCEPTOR | Panda.FLAG_GM_HW_ASCM_LONG | Panda.FLAG_GM_HW_CAM | Panda.FLAG_GM_HW_CAM_LONG

    assert gm_params(CAR.CHEVROLET_VOLT, pedal=True).to_dict() == expected.to_dict()

  @parameterized.expand([
    ({0x180: 4}, True),  # the camera harness's camera
    ({0x180: 8}, False),  # the gateway harness's chassis bus
    ({}, False),
  ])
  def test_harness(self, bus_2, pedal):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.CAMERA] = bus_2
    fingerprint[CanBus.POWERTRAIN][PEDAL_SENSOR_ADDRESS] = 6

    CP = CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], docs=False, experimental_long=False)

    assert bool(CP.flags & GMFlags.HAS_PEDAL) == pedal

  def test_limits(self):
    assert vars(CarControllerParams(gm_params(CAR.CHEVROLET_VOLT, pedal=True))) == vars(CarControllerParams(gm_params(CAR.CHEVROLET_VOLT)))

  # The panda blocks what openpilot sends a radar
  def test_radar(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.CAMERA][LKA_STEERING_ADDRESS] = 4
    fingerprint[CanBus.OBSTACLE][RADAR_HEADER_MSG] = 8
    fingerprint[CanBus.POWERTRAIN][PEDAL_SENSOR_ADDRESS] = 6

    assert CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], docs=False, experimental_long=False).radarUnavailable

  def test_steer_feedforward(self):
    assert GMCar(CAR.CHEVROLET_VOLT, pedal=True).CI.get_steer_feedforward_function() == CarInterface.get_steer_feedforward_volt


# FrogPilot variables
class TestGMSDGMFingerprints:
  def test_real_boot(self):
    traverse_boot = {
      190: 6, 193: 8, 197: 8, 201: 8, 208: 8, 209: 7, 211: 2, 241: 6, 249: 8, 288: 5, 289: 8, 298: 8, 304: 3, 309: 8, 313: 8, 320: 4, 322: 7, 328: 1, 352: 5,
      381: 8, 384: 4, 386: 8, 388: 8, 413: 8, 451: 8, 452: 8, 453: 6, 455: 7, 463: 3, 479: 3, 481: 7, 485: 8, 489: 8, 497: 8, 500: 6, 501: 8, 510: 8, 532: 6,
      560: 8, 562: 8, 563: 5, 608: 8, 609: 6, 610: 6, 611: 6, 612: 8, 613: 8, 707: 8, 715: 8, 717: 5, 753: 5, 761: 7, 840: 5, 842: 5, 844: 8, 869: 4, 880: 6,
      977: 8, 1001: 8, 1011: 6, 1017: 8, 1020: 8, 1033: 7, 1034: 7, 1217: 8, 1221: 5, 1233: 8, 1249: 8, 1259: 8, 1261: 7, 1263: 4, 1265: 8, 1267: 1, 1280: 4,
      1296: 4, 1300: 8, 1930: 7
    }

    assert fingerprinted_car(traverse_boot) == CAR.CHEVROLET_TRAVERSE
