import os

import openpilot.cereal.messaging as messaging

from unittest import mock

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, car_helpers, gen_empty_fingerprint, structs
from opendbc.car.can_definitions import CanData
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.docs import get_all_car_docs
from opendbc.car.docs_definitions import Column, ExtraCarsColumn
from opendbc.car.gm import gmcan
from opendbc.car.gm.carstate import CarState
from opendbc.car.gm.fingerprints import FALLBACK_FINGERPRINTS, FINGERPRINTS, FW_VERSIONS
from opendbc.car.gm.interface import CarInterface
from opendbc.car.gm.radar_interface import RADAR_HEADER_MSG, RadarInterface
from opendbc.car.gm.tests.test_gm import CAMERA_DIAGNOSTIC_ADDRESS, VOLT_ASCM_MESSAGES, recognize
from opendbc.car.gm.values import CAR, CC_ONLY_CAR, DBC, GM_RX_OFFSET, MODIFIED_CARS, PEDAL_CAR, AccState, CanBus, CarControllerParams, CruiseButtons, \
                                  Footnote, GMFlags, GMSafetyFlags
from opendbc.car.honda.interface import CarInterface as HondaInterface
from opendbc.car.honda.values import CAR as HONDA
from opendbc.safety.tests.libsafety import libsafety_py
from openpilot.common.parameterized import parameterized
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import PEDAL_SENSOR_ADDRESS, gm_params

AEB_ADDRESS = 0x320
BUTTONS_ADDRESS = 0x1e1
FRICTION_BRAKE_ADDRESS = 0x315
PEDAL_COMMAND_ADDRESS = 0x200
STEERING_ADDRESS = 0x180

PT_DBC = DBC[CAR.CHEVROLET_BOLT_CC][Bus.pt]

START_FRAME = 1000

# Four button messages in a row from a 2020 Terrain or a 2017 Yukon XL, and the next one with SET or RES pressed.
# No log has a press of the distance button, so the second one is worked out. The third one's first message is from a press of SET
NO_ACC_BUTTONS = [
  (CAR.CHEVROLET_EQUINOX_CC, ("00000001001fcc", "000000010010ff", "000000010015ee", "00000001001add"), -1., "00000001003fac"),
  (CAR.CHEVROLET_EQUINOX_CC, ("000040010010fd", "000000010015ee", "00000001001add", "00000001001fcc"), -1., "000000010030df"),
  (CAR.CHEVROLET_SUBURBAN_CC, ("00000001013dae", "000000010212fd", "000000010317ec", "000000010018df"), 1., "00000001012dbe"),
]

# GAS_SENSOR from a real comma pedal, on an Acura RDX in commaCarSegments
PEDAL_FRAME = bytes.fromhex("01eb03d857c0")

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


def button_presses(sent):
  return [(message[0], decode(message)["ACCButtons"]) for message in sent_to(sent, BUTTONS_ADDRESS)]


def cc_long_car(candidate=CAR.CHEVROLET_BOLT_CC):
  car = GMCar(candidate, alpha_long=True)
  car.CI.CC.frame = START_FRAME

  return car


def decode(message):
  address, dat, bus = message[1:]

  parser = CANParser(PT_DBC, [(address, float("nan"))], bus)
  parser.update([(1, [(address, dat, bus)])])

  return parser.vl[address]


def fingerprinted_car(bus_0):
  can = [CanData(address=address, dat=bytes(length), src=CanBus.POWERTRAIN) for address, length in bus_0.items()]

  frames = iter([[], can])

  def can_recv(wait_for_one=False):
    return [next(frames, [])]

  with mock.patch.dict(os.environ, {"SKIP_FW_QUERY": "1"}):
    car_fingerprint, *_ = car_helpers.fingerprint(can_recv, lambda msgs: None, lambda multiplexing: None, None)

  return car_fingerprint


def held_car(candidate, pedal=True):
  car = GMCar(candidate, alpha_long=True, pedal=pedal)
  car.CI.CC.frame = START_FRAME
  car.set_signals("AcceleratorPedal2", CruiseState=AccState.STANDSTILL)

  return car


def pedal_car():
  car = GMCar(CAR.CHEVROLET_BOLT_CC, pedal=True)
  car.CI.CC.frame = START_FRAME

  # FrogPilot variables

  return car


def sent_to(sent, address):
  return [message for message in sent if message[1] == address]


class GMCar:
  def __init__(self, candidate, alpha_long=False, is_release=False, pedal=False):
    self.nanos = 0

    self.v_ego = 0.

    self.signals = {}

    self.packer = CANPacker(PT_DBC)

    self.CP = gm_params(candidate, alpha_long, is_release, pedal)

    self.CI = CarInterface(self.CP)

    self.read()

  def bus_frames(self):
    silent_buses = [CanBus.LOOPBACK]

    # A car without a camera sends nothing on bus 2
    if self.CP.flags & GMFlags.NO_CAMERA:
      silent_buses.append(CanBus.CAMERA)

    frames = []
    for parser in self.CI.can_parsers.values():
      if parser.bus not in silent_buses:
        for state in parser.message_states.values():
          frames.append(self.packer.make_can_msg(state.name, parser.bus, self.signals.get(state.name, {})))

    return frames

  def control(self, accel=0., cancel=False, driver_monitoring_escalation=False, enabled=False, long_active=False, resume=False):
    CC = structs.CarControl()
    CC.cruiseControl.cancel = cancel
    CC.cruiseControl.resume = resume
    CC.driverMonitoringEscalation = driver_monitoring_escalation
    CC.enabled = enabled
    CC.longActive = long_active

    CC.actuators.accel = accel

    # FrogPilot variables

    frame = self.CI.CC.frame
    self.actuators_output, sends = self.CI.apply(CC.as_reader(), self.nanos)

    return [(frame, *message) for message in sends]

  def press(self, frames, accel):
    return button_presses(self.run(frames, accel=accel, enabled=True, long_active=True))

  def read(self):
    self.nanos += 10_000_000

    CS = self.CI.update([(self.nanos, self.bus_frames())])
    CS.vEgo = self.v_ego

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


class TestGMCarSetup(OpenpilotTestCase):
  def test_acc_car(self):
    safety_param = gm_params(CAR.CHEVROLET_BOLT_EUV, alpha_long=True).safetyConfigs[0].safetyParam

    assert safety_param == GMSafetyFlags.EV | GMSafetyFlags.HW_CAM | GMSafetyFlags.HW_CAM_LONG

  @parameterized.expand([
    (CAR.CADILLAC_CT6_CC, False, True, GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACC),
    (CAR.CHEVROLET_BOLT_CC, True, False, GMSafetyFlags.EV | GMSafetyFlags.HW_CAM | GMSafetyFlags.HW_CAM_LONG | GMSafetyFlags.NO_ACC),
    (CAR.CHEVROLET_EQUINOX_CC, False, False, GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACC),
    (CAR.CHEVROLET_SUBURBAN_CC, False, False, GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACC | GMSafetyFlags.NO_ACC_PCM_CRUISE),

    # FrogPilot variables
    (CAR.CHEVROLET_VOLT_CC, False, True, GMSafetyFlags.EV | GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACC),
  ])
  def test_no_acc_release(self, candidate, cc_long, dashcam_only, safety_param):
    CP = gm_params(candidate, alpha_long=True, is_release=True)

    assert CP.dashcamOnly == dashcam_only
    assert bool(CP.flags & GMFlags.CC_LONG) == cc_long
    assert CP.openpilotLongitudinalControl == cc_long
    assert CP.pcmCruise
    assert CP.safetyConfigs[0].safetyParam == safety_param

  def test_no_acc_test_build(self):
    for candidate in CC_ONLY_CAR:
      CP = gm_params(candidate, alpha_long=True)

      assert CP.flags & GMFlags.CC_LONG, candidate
      assert CP.openpilotLongitudinalControl, candidate
      assert CP.safetyConfigs[0].safetyParam & GMSafetyFlags.HW_CAM_LONG, candidate
      assert not CP.dashcamOnly, candidate

  def test_pedal_car(self):
    CP = gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True, pedal=True)

    assert not CP.alphaLongitudinalAvailable
    assert CP.autoResumeSng
    assert CP.openpilotLongitudinalControl
    assert not CP.pcmCruise

    assert CP.flags == GMFlags.HAS_PEDAL | GMFlags.PEDAL_LONG

    assert CP.minEnableSpeed < 0.

    assert CP.safetyConfigs[0].safetyParam == GMSafetyFlags.EV | GMSafetyFlags.GAS_INTERCEPTOR | GMSafetyFlags.HW_CAM | GMSafetyFlags.NO_ACC

  def test_steering(self):
    car = GMCar(CAR.CHEVROLET_BOLT_CC)

    assert car.CP.lateralTuning.which() == "torque"
    assert car.CI.torque_from_lateral_accel() != car.CI.torque_from_lateral_accel_linear

  def test_volt_engage_speed(self):
    assert gm_params(CAR.CHEVROLET_VOLT).minEnableSpeed < 0.
    assert gm_params(CAR.CHEVROLET_VOLT, is_release=True).minEnableSpeed > 0.


class TestGMCCLongButtons(OpenpilotTestCase):
  def test_acc_car(self):
    car = GMCar(CAR.CHEVROLET_BOLT_EUV, alpha_long=True)
    car.CI.CC.frame = START_FRAME
    car.set_signals("AcceleratorPedal2", CruiseState=AccState.ACTIVE)

    sent = car.run(8, accel=-1., enabled=True, long_active=True) + car.run(20, cancel=True)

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
    car = cc_long_car()
    car.set_cruise(speed, set_speed)

    assert [button for _, button in car.press(1, accel)] == presses

  @parameterized.expand([
    (CAR.CHEVROLET_EQUINOX_CC, -0.2501, [CruiseButtons.CANCEL]),
    (CAR.CHEVROLET_EQUINOX_CC, -0.2499, []),
    (CAR.CHEVROLET_VOLT_CC, -0.2501, [CruiseButtons.CANCEL]),
  ])
  def test_at_floor_gentle(self, candidate, accel, presses):
    car = cc_long_car(candidate)
    car.set_cruise(24.5, 24.)

    assert [button for _, button in car.press(1, accel)] == presses

  # The press that turns openpilot on counts too
  def test_driver_press(self):
    car = cc_long_car()
    car.set_cruise(60., 60.)
    car.set_signals("ASCMSteeringButton", ACCButtons=CruiseButtons.RES_ACCEL)
    car.run(8)

    car.set_signals("ASCMSteeringButton", ACCButtons=CruiseButtons.UNPRESS)

    assert car.press(24, -3.) == [(START_FRAME + 28, CruiseButtons.DECEL_SET)]

  @parameterized.expand([(25., []), (26., [(START_FRAME, CruiseButtons.DECEL_SET)])])
  def test_forced_slowdown(self, set_speed, presses):
    car = cc_long_car()
    car.set_cruise(23., set_speed)

    assert button_presses(car.run(1, accel=-1., driver_monitoring_escalation=True, enabled=True, long_active=True)) == presses

  # At its lowest set speed in mph, but not in km/h
  def test_kph(self):
    car = cc_long_car()
    car.set_cruise_kph(40.1, 39.)

    assert car.press(1, -1.) == []

  def test_long_inactive(self):
    car = cc_long_car()
    car.set_cruise(60., 60.)

    assert not button_presses(car.run(8, accel=-1., enabled=True))

  @parameterized.expand([
    (-1., 56.99, CruiseButtons.DECEL_SET, 24),
    (-1., 57.01, CruiseButtons.DECEL_SET, 48),
    (-1., 60., CruiseButtons.DECEL_SET, 48),
    (-3., 60., CruiseButtons.DECEL_SET, 24),
    (1., 60., CruiseButtons.RES_ACCEL, 48),
    (1., 63.01, CruiseButtons.RES_ACCEL, 24),
  ])
  def test_press_period(self, accel, speed, button, period):
    car = cc_long_car()
    car.set_cruise(speed, 60.)

    assert car.press(52, accel)[:2] == [(START_FRAME, button), (START_FRAME + period, button)]

  @parameterized.expand([
    (-0.3, 39.5, 40., [(START_FRAME, CruiseButtons.DECEL_SET), (START_FRAME + 96, CruiseButtons.DECEL_SET)]),
    (0.3, 100., 100., [(START_FRAME, CruiseButtons.RES_ACCEL), (START_FRAME + 96, CruiseButtons.RES_ACCEL)]),
  ])
  def test_press_period_kph(self, accel, speed, set_speed, presses):
    car = cc_long_car()
    car.set_cruise_kph(speed, set_speed)

    assert car.press(100, accel)[:2] == presses

  def test_repeat_cancel(self):
    car = cc_long_car()
    car.set_cruise(24.5, 24.)

    assert car.press(12, -1.) == [(START_FRAME, CruiseButtons.CANCEL), (START_FRAME + 8, CruiseButtons.CANCEL)]


class TestGMCCLongCancel(OpenpilotTestCase):
  def test_cruise_off(self):
    car = cc_long_car()
    car.set_cruise(60., 60.)
    car.run(8, enabled=True, long_active=True)

    car.set_signals("ECMEngineStatus", CruiseActive=0)

    assert not car.press(24, 1.)

    car.set_signals("ECMEngineStatus", CruiseActive=1)

    assert not button_presses(car.run(20, cancel=True))

  def test_disengage(self):
    car = cc_long_car()
    car.set_cruise(60., 60.)
    car.set_signals("ASCMSteeringButton", RollingCounter=3)

    assert not button_presses(car.run(5, enabled=True, long_active=True))

    messages = sent_to(car.run(6, cancel=True), BUTTONS_ADDRESS)

    cancel = gmcan.create_buttons(car.packer, CanBus.POWERTRAIN, 0, CruiseButtons.CANCEL)
    assert messages == [(START_FRAME + offset, *cancel) for offset in (5, 10)]

  def test_held_button(self):
    car = cc_long_car()
    car.set_cruise(60., 60.)
    car.set_signals("ASCMSteeringButton", ACCButtons=CruiseButtons.DECEL_SET)
    car.run(5, enabled=True, long_active=True)

    assert button_presses(car.run(10, cancel=True)) == [(START_FRAME + offset, CruiseButtons.CANCEL) for offset in (9, 14)]


class TestGMFallbackFingerprints(OpenpilotTestCase):
  def test_camera_version(self):
    # the Equinox with ACC can have the same camera
    messages = FALLBACK_FINGERPRINTS[CAR.CHEVROLET_EQUINOX_CC][0]

    assert recognize(None, messages, FW_VERSIONS[CAR.CHEVROLET_EQUINOX]) == CAR.CHEVROLET_EQUINOX_CC

    # without ACC and not on our list, by the lengths newer ones send
    assert recognize(None, {**messages, 304: 3, 320: 4}, FW_VERSIONS[CAR.CHEVROLET_EQUINOX]) is None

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
    main_bus = [CanData(address, bytes(length), CanBus.POWERTRAIN)
                for address, length in FALLBACK_FINGERPRINTS[CAR.CADILLAC_ESCALADE_ESV_2016_CAD][0].items()]
    radar_bus = [CanData(address, bytes(length), CanBus.OBSTACLE) for address, length in FINGERPRINTS[CAR.CADILLAC_ESCALADE_ESV][0].items()]

    frames = iter([main_bus, *[[]] * 150, radar_bus])

    car_fingerprint, _ = car_helpers.can_fingerprint(lambda wait_for_one=False: [next(frames, [])])

    assert car_fingerprint == CAR.CADILLAC_ESCALADE_ESV

  def test_no_match(self):
    assert fingerprinted_car({**FALLBACK_FINGERPRINTS[CAR.CHEVROLET_EQUINOX_CC][0], 0x7ff: 8}) is None

  def test_spanning_lists(self):
    bus_0 = {**FALLBACK_FINGERPRINTS[CAR.CHEVROLET_BOLT_2018][1], 368: 3}

    assert fingerprinted_car(bus_0) == CAR.CHEVROLET_BOLT_2018

  def test_volt_ascm_harness(self):
    frames = iter([[CanData(address, bytes(length), src) for address, length in VOLT_ASCM_MESSAGES.items() for src in (CanBus.POWERTRAIN, CanBus.CAMERA)]])

    candidate, fingerprint = car_helpers.can_fingerprint(lambda wait_for_one=False: [next(frames, [])])

    assert candidate == CAR.CHEVROLET_VOLT

    for is_release in (False, True):
      CP = CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], True, is_release, False)

      assert CP.carFingerprint == CAR.CHEVROLET_VOLT_ASCM, is_release
      assert CP.dashcamOnly == is_release
      assert not CP.openpilotLongitudinalControl, is_release


class TestGMNoACCButtons(OpenpilotTestCase):
  @parameterized.expand(NO_ACC_BUTTONS)
  def test_own_messages(self, candidate, before, accel, message):
    car = cc_long_car(candidate)
    car.set_cruise(60., 60.)
    car.set_signals("AcceleratorPedal2", CruiseState=AccState.ACTIVE)

    for own_message in before:
      car.set_signals("ASCMSteeringButton", **decode((None, BUTTONS_ADDRESS, bytes.fromhex(own_message), CanBus.POWERTRAIN)))
      car.read()

    sent = car.control(accel=accel, enabled=True, long_active=True)

    assert sent_to(sent, BUTTONS_ADDRESS) == [(START_FRAME, BUTTONS_ADDRESS, bytes.fromhex(message), CanBus.POWERTRAIN)]


class TestGMNoACCCarState(OpenpilotTestCase):
  def test_acc_car(self):
    car = GMCar(CAR.CHEVROLET_BOLT_EUV)
    car.set_signals("ASCMActiveCruiseControlStatus", ACCCruiseState=1, ACCSpeedSetpoint=100.)

    CS = car.read()

    assert CS.cruiseState.nonAdaptive
    self.assertAlmostEqual(CS.cruiseState.speed, 100. * CV.KPH_TO_MS, places=4)

  @parameterized.expand([
    (CAR.CHEVROLET_BOLT_CC, "AcceleratorPedal2", {"CruiseState": AccState.FAULTED}, False),
    (CAR.CHEVROLET_BOLT_EUV, "AcceleratorPedal2", {"CruiseState": AccState.FAULTED}, True),
    (CAR.CHEVROLET_BOLT_EUV, "EBCMFrictionBrakeStatus", {"FrictionBrakeUnavailable": 1}, True),
    (CAR.CHEVROLET_SUBURBAN_CC, "AcceleratorPedal2", {"CruiseState": AccState.FAULTED}, True),
    (CAR.CHEVROLET_SUBURBAN_CC, "EBCMFrictionBrakeStatus", {"FrictionBrakeUnavailable": 1}, False),
  ])
  def test_acc_fault(self, candidate, message, signals, faulted):
    car = GMCar(candidate)
    car.set_signals(message, **signals)

    assert car.read().accFaulted == faulted

  @parameterized.expand([(CAR.CHEVROLET_BOLT_CC, True), (CAR.CHEVROLET_SUBURBAN_CC, False), (CAR.GMC_YUKON, False)])
  def test_cruise_state(self, candidate, ecm_cruise):
    car = GMCar(candidate)
    car.set_signals("AcceleratorPedal2", CruiseState=AccState.OFF)
    car.set_signals("ECMCruiseControl", CruiseSetSpeed=100.)
    car.set_signals("ECMEngineStatus", CruiseActive=1)

    CS = car.read()

    assert CS.cruiseState.enabled == ecm_cruise
    self.assertAlmostEqual(CS.cruiseState.speed, 100. * CV.KPH_TO_MS, places=4)


class TestGMNoACCDocs(OpenpilotTestCase):
  @parameterized.expand([(CAR.CHEVROLET_BOLT_CC, "openpilot available"), (CAR.CHEVROLET_EQUINOX_CC, "None")])
  def test_car_list(self, candidate, longitudinal):
    car = next(car for car in get_all_car_docs() if car.car_fingerprint == candidate)

    assert Footnote.NO_ACC in car.footnotes
    assert car.get_extra_cars_column(ExtraCarsColumn.SUPPORT) == "[Community](#community)"
    assert 'harness=GM"' in str(car.row[Column.HARDWARE])
    assert car.row[Column.LONGITUDINAL] == longitudinal


class TestGMNoACCFingerprints(OpenpilotTestCase):
  @parameterized.expand([*((car_model, False, FALLBACK_FINGERPRINTS[car_model]) for car_model in sorted(CC_ONLY_CAR)),
                         (CAR.CHEVROLET_SUBURBAN_CC, False, (NO_ACC_YUKON_XL_BOOT,)),
                         *((car_model, True, FALLBACK_FINGERPRINTS[car_model]) for car_model in sorted(PEDAL_CAR))])
  def test_can_valid(self, candidate, pedal, fingerprints):
    packer = CANPacker(PT_DBC)

    for index, finger in enumerate(fingerprints):
      frames = [CanData(address=address, dat=bytes(length), src=CanBus.POWERTRAIN) for address, length in finger.items() if address != PEDAL_SENSOR_ADDRESS]
      frames += [CanData(address=address, dat=bytes(finger[address]), src=CanBus.CAMERA) for address in (AEB_ADDRESS, STEERING_ADDRESS)]

      CI = CarInterface(gm_params(candidate, pedal=pedal))

      for step in range(1, 6):
        CS = CI.update([(step * 10_000_000, [*frames, packer.make_can_msg("GAS_SENSOR", CanBus.POWERTRAIN, {})])])

      assert CS.canValid, index


# The list only holds cars a drive has shown to run without a camera, so these tests put every car on it
@mock.patch("opendbc.car.gm.interface.NO_CAMERA_CAR", set(CAR))
class TestGMNoCamera(OpenpilotTestCase):
  def test_can_valid(self):
    # The pedal's fingerprint has traffic on bus 0 and no AEBCmd on bus 2
    car = GMCar(CAR.CHEVROLET_BOLT_EUV, pedal=True)

    for _ in range(5):
      CS = car.read()

    assert car.CP.flags & GMFlags.NO_CAMERA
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

    CP = CarInterface.get_params(candidate, fingerprint, [], False, False, False)

    assert bool(CP.flags & GMFlags.NO_CAMERA) == no_camera

  def test_with_camera(self):
    # Without a pedal, gm_params leaves bus 0 empty, so the car isn't taken for one without a camera
    car = GMCar(CAR.CHEVROLET_BOLT_EUV)
    car.set_signals("AEBCmd", AEBCmdActive=1)
    car.set_signals("ASCMLKASteeringCmd", RollingCounter=3)

    CS = car.read()

    assert isinstance(car.CI.CS, CarState)

    assert not car.CP.flags & GMFlags.NO_CAMERA
    assert car.CI.CS.cam_lka_steering_cmd_counter == 3
    assert CS.stockAeb


class TestGMPanda(OpenpilotTestCase):
  @parameterized.expand([(False, False), (False, True), (True, False)])
  def test_commands_allowed(self, alpha_long, pedal):
    car = GMCar(CAR.CHEVROLET_BOLT_CC, alpha_long, pedal=pedal)
    car.set_cruise(60., 60.)

    safety = libsafety_py.libsafety
    safety.set_safety_hooks(car.CP.safetyConfigs[0].safetyModel.raw, car.CP.safetyConfigs[0].safetyParam)
    safety.set_cruise_engaged_prev(True)

    for controls in ({"accel": -3., "enabled": True, "long_active": True}, {"accel": 1., "enabled": True, "long_active": True}, {"cancel": True}):
      safety.set_controls_allowed("enabled" in controls)

      for _, address, dat, bus in car.run(100, **controls):
        assert safety.safety_tx_hook(libsafety_py.make_CANPacket(address, bus, dat)), (controls, hex(address))


class TestGMPedal(OpenpilotTestCase):
  def test_acc_car_release(self):
    car = GMCar(CAR.CHEVROLET_BOLT_EUV, alpha_long=True, is_release=True, pedal=True)
    car.CI.CC.frame = START_FRAME
    car.set_signals("GAS_SENSOR", INTERCEPTOR_GAS=600, INTERCEPTOR_GAS2=600)

    assert not car.read().gasPressed

    assert not sent_to(car.run(8, accel=1., enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS)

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
  def test_command(self, accel, speed, pedal):
    car = pedal_car()
    car.v_ego = speed

    (message,) = sent_to(car.run(1, accel=accel, enabled=True, long_active=True), PEDAL_COMMAND_ADDRESS)

    command = decode(message)
    if pedal > 0.:
      self.assertAlmostEqual(command["GAS_COMMAND"], pedal * 255., delta=0.07)
      self.assertAlmostEqual(command["GAS_COMMAND2"], pedal * 255., delta=0.13)
    else:
      assert not any(message[2][:4])

    assert command["ENABLE"] == (pedal > 0.)

  @parameterized.expand([(551, False), (552, True)])
  def test_gas_pressed(self, gas2, pressed):
    car = pedal_car()
    car.set_signals("AcceleratorPedal2", AcceleratorPedal2=255)
    car.set_signals("GAS_SENSOR", INTERCEPTOR_GAS=550, INTERCEPTOR_GAS2=gas2)

    assert car.read().gasPressed == pressed

  def test_hold_cruise_off(self):
    car = pedal_car()
    car.set_cruise(60., 60.)
    car.set_signals("ASCMSteeringButton", ACCButtons=CruiseButtons.DECEL_SET)

    assert button_presses(car.run(1, cancel=True, enabled=True, long_active=True)) == [(START_FRAME, CruiseButtons.CANCEL)]

  def test_messages(self):
    parser = CANParser(PT_DBC, [("GAS_SENSOR", 0)], CanBus.POWERTRAIN)
    parser.update([(1, [(PEDAL_SENSOR_ADDRESS, PEDAL_FRAME, CanBus.POWERTRAIN)])])

    assert parser.vl["GAS_SENSOR"]["INTERCEPTOR_GAS"] == 0x1eb
    assert parser.vl["GAS_SENSOR"]["INTERCEPTOR_GAS2"] == 0x3d8

    bad_checksum = PEDAL_FRAME[:-1] + bytes([PEDAL_FRAME[-1] ^ 0xff])
    assert not parser.update([(2, [(PEDAL_SENSOR_ADDRESS, bad_checksum, CanBus.POWERTRAIN)])])

  @parameterized.expand([
    ({"long_active": False}, {}),
    ({}, {"EBCMRegenPaddle": {"RegenPaddle": 1}}),
    ({}, {"ECMEngineStatus": {"BrakePressed": 1}}),
  ])
  def test_no_gas(self, controls, signals):
    car = pedal_car()
    car.v_ego = 20.

    for message, values in signals.items():
      car.set_signals(message, **values)

    (message,) = sent_to(car.run(1, **{"accel": 1., "enabled": True, "long_active": True, **controls}), PEDAL_COMMAND_ADDRESS)

    assert not any(message[2][:4])
    assert not decode(message)["ENABLE"]

  def test_rate_and_counter(self):
    messages = sent_to(pedal_car().run(72), PEDAL_COMMAND_ADDRESS)

    assert [message[0] for message in messages] == list(range(START_FRAME, START_FRAME + 72, 4))

    for message in messages:
      assert decode(message)["COUNTER_PEDAL"] == message[0] // 4 % 16, message[0]

  def test_single_pedal_mode(self):
    car = pedal_car()

    card = Car(CI=car.CI, RI=RadarInterface(car.CP))

    sm = messaging.SubMaster(["opgmCarState"])

    for active in (1, 0):
      car.set_signals("EVDriveMode", SinglePedalModeActive=active)

      card.state_publish(car.read(), None)
      sm.update(1000)

      assert sm["opgmCarState"].singlePedalMode == active, active

  def test_single_pedal_mode_other_brand(self):
    CP = HondaInterface.get_non_essential_params(HONDA.HONDA_CIVIC)
    CP.flags |= GMFlags.PEDAL_LONG.value

    card = Car(CI=HondaInterface(CP), RI=RadarInterface(pedal_car().CP))

    sm = messaging.SubMaster(["opgmCarState"])

    card.state_publish(structs.CarState(), None)
    sm.update(0)

    assert not sm.updated["opgmCarState"]


class TestGMPedalStandstill(OpenpilotTestCase):
  def test_acc_commands(self):
    commands = []
    for pedal in (False, True):
      car = held_car(CAR.CHEVROLET_BOLT_EUV, pedal)

      sent = car.run(20, accel=-1., enabled=True, long_active=True, resume=True) + car.run(20, accel=1., enabled=True, long_active=True, resume=True)

      commands.append([message for message in sent if message[1] != PEDAL_COMMAND_ADDRESS])

    stock_commands, pedal_commands = commands

    assert sent_to(stock_commands, FRICTION_BRAKE_ADDRESS)
    assert pedal_commands == stock_commands

  def test_car_params(self):
    assert gm_params(CAR.CHEVROLET_BOLT_EUV, pedal=True).to_dict() == gm_params(CAR.CHEVROLET_BOLT_EUV_MODIFIED).to_dict()

    expected = gm_params(CAR.CHEVROLET_BOLT_EUV_MODIFIED, alpha_long=True)
    expected.autoResumeSng = True
    expected.flags |= GMFlags.HAS_PEDAL.value
    expected.safetyConfigs[0].safetyParam |= GMSafetyFlags.GAS_INTERCEPTOR.value

    assert gm_params(CAR.CHEVROLET_BOLT_EUV, alpha_long=True, pedal=True).to_dict() == expected.to_dict()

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
    car = held_car(CAR.CHEVROLET_BOLT_EUV)

    for message, values in signals.items():
      car.set_signals(message, **values)

    (message,) = sent_to(car.run(1, **{"accel": 1., "enabled": True, "long_active": True, "resume": True, **controls}), PEDAL_COMMAND_ADDRESS)

    assert not any(message[2][:4])
    assert not decode(message)["ENABLE"]

  def test_release(self):
    for candidate in (CAR.CHEVROLET_BOLT_EUV, CAR.CHEVROLET_EQUINOX, CAR.CHEVROLET_SILVERADO, CAR.CHEVROLET_TRAILBLAZER, CAR.CHEVROLET_TRAX,
                      CAR.CHEVROLET_VOLT):
      for is_release in (False, True):
        CP = gm_params(candidate, alpha_long=True, is_release=is_release, pedal=True)

        assert CP.carFingerprint == f"{candidate}_MODIFIED", (candidate, is_release)
        assert bool(CP.flags & GMFlags.HAS_PEDAL) != is_release, (candidate, is_release)

        assert vars(CarControllerParams(CP)) == vars(CarControllerParams(gm_params(candidate, alpha_long=True))), (candidate, is_release)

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
    car = held_car(candidate)

    (message,) = sent_to(car.run(1, accel=-1., enabled=True, long_active=True, resume=True), PEDAL_COMMAND_ADDRESS)

    assert (int.from_bytes(message[2][:2]), int.from_bytes(message[2][2:4])) == (gas, gas2)
    assert decode(message)["ENABLE"]


class TestGMRenamedCar(OpenpilotTestCase):
  @parameterized.expand([
    (CAR.CHEVROLET_BOLT_EUV, True, True),
    (CAR.CHEVROLET_BOLT_EUV_MODIFIED, False, True),
    (CAR.CHEVROLET_SILVERADO, True, False),
  ])
  def test_previous_car(self, previous_car, pedal, same_car):
    params = Params()
    params.put("CarParamsPersistent", gm_params(previous_car).to_bytes(), block=True)

    car = GMCar(CAR.CHEVROLET_BOLT_EUV, pedal=pedal)
    Car(CI=car.CI, RI=RadarInterface(car.CP))

    previous_CP = messaging.log_from_bytes(params.get("CarParamsPrevRoute"), structs.CarParams)

    assert (previous_CP.carFingerprint == car.CP.carFingerprint) == same_car


# With openpilot only steering
class TestGMStockCancel(OpenpilotTestCase):
  @parameterized.expand([(CAR.CHEVROLET_BOLT_CC, CanBus.POWERTRAIN, 0), (CAR.CHEVROLET_BOLT_EUV, CanBus.CAMERA, 3)])
  def test_delayed_cancel(self, candidate, bus, counter):
    car = GMCar(candidate)
    car.CI.CC.frame = START_FRAME
    car.set_cruise(60., 60.)
    car.set_signals("ASCMSteeringButton", RollingCounter=3)
    car.run(20, enabled=True)

    messages = sent_to(car.run(16, cancel=True), BUTTONS_ADDRESS)

    cancel = gmcan.create_buttons(car.packer, bus, counter, CruiseButtons.CANCEL)
    assert messages == [(START_FRAME + offset, *cancel) for offset in (30, 35)]

    assert not button_presses(car.run(6))


class TestGMStockFingerprints(OpenpilotTestCase):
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


class TestGMVoltPedal(OpenpilotTestCase):
  @parameterized.expand([(7, 1, False), (8, 0, True)])
  def test_brake_pressed(self, position, ecm_brake, pressed):
    car = GMCar(CAR.CHEVROLET_VOLT, pedal=True)
    car.set_signals("EBCMBrakePedalPosition", BrakePedalPosition=position)
    car.set_signals("ECMEngineStatus", BrakePressed=ecm_brake)

    assert car.read().brakePressed == pressed

  def test_brake_pressed_unused_pedal(self):
    car = GMCar(CAR.CHEVROLET_VOLT_MODIFIED)
    car.set_signals("ECMAcceleratorPos", BrakePedalPos=8)

    assert car.read().brakePressed

  def test_car_params(self):
    expected = gm_params(CAR.CHEVROLET_VOLT_MODIFIED)
    expected.autoResumeSng = True
    expected.dashcamOnly = False
    expected.flags |= GMFlags.HAS_PEDAL.value
    expected.minEnableSpeed = -1.
    expected.networkLocation = structs.CarParams.NetworkLocation.fwdCamera
    safety_flags = GMSafetyFlags.GAS_INTERCEPTOR | GMSafetyFlags.HW_ASCM_LONG | GMSafetyFlags.HW_CAM | GMSafetyFlags.HW_CAM_LONG
    expected.safetyConfigs[0].safetyParam |= safety_flags.value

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

    CP = CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], False, False, False)

    assert bool(CP.flags & GMFlags.HAS_PEDAL) == pedal

  def test_limits(self):
    assert vars(CarControllerParams(gm_params(CAR.CHEVROLET_VOLT, pedal=True))) == vars(CarControllerParams(gm_params(CAR.CHEVROLET_VOLT)))

  # The panda blocks what openpilot sends a radar
  def test_radar(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.CAMERA][STEERING_ADDRESS] = 4
    fingerprint[CanBus.OBSTACLE][RADAR_HEADER_MSG] = 8
    fingerprint[CanBus.POWERTRAIN][PEDAL_SENSOR_ADDRESS] = 6

    assert CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], False, False, False).radarUnavailable

  def test_steer_feedforward(self):
    assert GMCar(CAR.CHEVROLET_VOLT, pedal=True).CI.get_steer_feedforward_function() == CarInterface.get_steer_feedforward_volt
