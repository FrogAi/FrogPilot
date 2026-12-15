import json

import openpilot.cereal.messaging as messaging

from unittest import mock

from opendbc.can import CANPacker
from opendbc.car import Bus, car_helpers, gen_empty_fingerprint, structs
from opendbc.car.can_definitions import CanData
from opendbc.car.docs import get_params_for_docs
from opendbc.car.hyundai.values import CAR as HYUNDAI
from opendbc.car.toyota.values import CAR, DSU_HARNESS_CAR, MODIFIED_CARS, UNPLUGGED_DSU_CAR, UNPLUGGED_DSU_MESSAGES, ToyotaFlags, ToyotaSafetyFlags
from opendbc.car.vin import VIN_UNKNOWN
from openpilot.common.parameterized import parameterized
from openpilot.common.params import ParamKeyFlag, Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.locationd.test.test_torqued import learned_factor
from openpilot.selfdrive.selfdrived import selfdrived

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.frogpilot.selfdrive.car.tests.test_toyota_pedal import ACC_CONTROL_ADDRESS, SMART_DSU_ADDRESS
from openpilot.opgm.selfdrive.car.tests.test_gm import sent_to
from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import PEDAL_SENSOR_ADDRESS

ButtonType = structs.CarState.ButtonEvent.Type
Ecu = structs.CarParams.Ecu

ACC_CONTROL_COPY_ADDRESS = 0x2AA
PCS_HUD_ADDRESS = 0x411
PRE_COLLISION_ADDRESS = 0x283

# The steering, gas and brake, and dash messages that openpilot sends these cars with any add-on
USUAL_ADDRESSES = {0x2E4, ACC_CONTROL_ADDRESS, 0x412}

# Without an add-on, openpilot can't be engaged at a stop in these
MIN_SPEED_CAR = (CAR.LEXUS_ES, CAR.LEXUS_GS_F, CAR.LEXUS_IS, CAR.LEXUS_RC, CAR.TOYOTA_AVALON, CAR.TOYOTA_COROLLA, CAR.TOYOTA_HIGHLANDER,
                 CAR.TOYOTA_PRIUS_V, CAR.TOYOTA_RAV4, CAR.TOYOTA_RAV4H)

RADAR_ACC_CAR = (CAR.TOYOTA_CHR_TSS2, CAR.TOYOTA_RAV4_TSS2_2022, CAR.TOYOTA_RAV4_TSS2_2023)
RADAR_FILTER_CAR = (CAR.TOYOTA_CAMRY, CAR.TOYOTA_CHR, *RADAR_ACC_CAR)
SMART_DSU_CAR = (CAR.LEXUS_CTH, CAR.LEXUS_ES, CAR.LEXUS_NX, CAR.LEXUS_RX, CAR.TOYOTA_AVALON, CAR.TOYOTA_AVALON_2019, CAR.TOYOTA_CAMRY, CAR.TOYOTA_CHR,
                 CAR.TOYOTA_COROLLA, CAR.TOYOTA_HIGHLANDER, CAR.TOYOTA_PRIUS, CAR.TOYOTA_PRIUS_V, CAR.TOYOTA_RAV4, CAR.TOYOTA_RAV4H, CAR.TOYOTA_SIENNA,
                 *RADAR_ACC_CAR)

# In the newer software, the third byte holds a state and a counter, and the fourth a checksum
NEWER_SMART_DSU = [CanData(SMART_DSU_ADDRESS, dat, 0) for dat in (bytes((0, 0, 0, 1)), bytes((0, 0, 1, 0)))]
OLDER_SMART_DSU = CanData(SMART_DSU_ADDRESS, bytes(4), 0)


def add_on_params(candidate, alpha_long=False, dsu_harness=False, ecus=(), is_release=False, pedal=False, pre_collision=False, radar_filter=False,
                  smart_dsu=False):
  with recognize(candidate, ecus, pedal, pre_collision, radar_filter, smart_dsu):
    return car_helpers.get_car(mock.Mock(), mock.Mock(), mock.Mock(), alpha_long, is_release, dsu_harness=dsu_harness).CP


def recognize(candidate, ecus=(), pedal=False, pre_collision=False, radar_filter=False, smart_dsu=False):
  fingerprint = gen_empty_fingerprint()

  # A C-HR's own radar uses the SmartDSU's address on this bus
  fingerprint[1][SMART_DSU_ADDRESS] = 8

  if pedal:
    fingerprint[0][PEDAL_SENSOR_ADDRESS] = 6

  if pre_collision:
    fingerprint[0][PRE_COLLISION_ADDRESS] = 7

  if radar_filter:
    fingerprint[0][ACC_CONTROL_COPY_ADDRESS] = 8

  if smart_dsu:
    fingerprint[0][SMART_DSU_ADDRESS] = 4

  car_fw = [structs.CarParams.CarFw(ecu=ecu) for ecu in ecus]

  fingerprinted = (candidate, fingerprint, VIN_UNKNOWN, car_fw, structs.CarParams.FingerprintSource.can, True)

  return mock.patch.object(car_helpers, "fingerprint", return_value=fingerprinted)


class UnpluggedDSUCar(SimulatedCar):
  def __init__(self, candidate):
    super().__init__(add_on_params(candidate, ecus=(Ecu.engine,)))

  def read(self, silent_messages=("ACC_CONTROL", "PCS_HUD", "PRE_COLLISION")):
    return super().read(silent_messages)


class TestToyotaAddOns(OpenpilotTestCase):
  # An add-on's gains are the newer cars'
  def test_accel_command(self):
    commands = []
    for CP in (add_on_params(CAR.TOYOTA_PRIUS, dsu_harness=True), add_on_params(CAR.TOYOTA_PRIUS_TSS2)):
      car = SimulatedCar(CP)
      car.set_signals("ACC_CONTROL", ACC_TYPE=1)
      car.set_signals("PCM_CRUISE", GAS_RELEASED=1)
      car.set_speed(36.)

      commands.append(sent_to(car.run(40, accel=0.5, long_control_state="pid"), ACC_CONTROL_ADDRESS))

    assert commands[0] == commands[1]

  def test_no_add_on(self):
    for platform in CAR:
      stock_platform = platform.removesuffix("_MODIFIED")

      CP = add_on_params(platform)

      assert CP.carFingerprint == platform
      assert (CP.minEnableSpeed > 0.) == (stock_platform in MIN_SPEED_CAR), platform
      assert CP.openpilotLongitudinalControl == (platform.config.flags & (ToyotaFlags.RADAR_ACC | ToyotaFlags.TSS2) == ToyotaFlags.TSS2), platform
      assert bool(add_on_params(platform, alpha_long=True).flags & ToyotaFlags.DISABLE_RADAR) == (stock_platform in RADAR_ACC_CAR), platform

      if platform not in DSU_HARNESS_CAR:
        assert add_on_params(platform, dsu_harness=True).to_dict() == CP.to_dict(), platform

      if stock_platform not in RADAR_FILTER_CAR:
        assert add_on_params(platform, radar_filter=True).to_dict() == CP.to_dict(), platform

      if stock_platform not in SMART_DSU_CAR:
        assert add_on_params(platform, smart_dsu=True).to_dict() == CP.to_dict(), platform

      if stock_platform not in UNPLUGGED_DSU_CAR:
        CP_with_dsu = add_on_params(platform, ecus=(Ecu.engine,), pre_collision=True)

        assert add_on_params(platform, ecus=(Ecu.engine,)).to_dict() == CP_with_dsu.to_dict(), platform

  def test_pedal(self):
    expected = add_on_params(CAR.TOYOTA_PRIUS, dsu_harness=True)
    expected.flags |= ToyotaFlags.HAS_PEDAL.value
    expected.safetyConfigs[0].safetyParam |= ToyotaSafetyFlags.GAS_INTERCEPTOR.value

    assert add_on_params(CAR.TOYOTA_PRIUS, dsu_harness=True, pedal=True).to_dict() == expected.to_dict()


class TestToyotaDSUHarness(OpenpilotTestCase):
  def test_car_params(self):
    for stock_platform in DSU_HARNESS_CAR & MODIFIED_CARS.keys():
      expected = add_on_params(stock_platform)
      expected.autoResumeSng = True
      expected.carFingerprint = MODIFIED_CARS[stock_platform]
      expected.flags |= ToyotaFlags.DSU_HARNESS.value
      expected.minEnableSpeed = -1.
      expected.openpilotLongitudinalControl = True
      expected.safetyConfigs[0].safetyParam &= ~ToyotaSafetyFlags.STOCK_LONGITUDINAL.value

      for platform in (stock_platform, MODIFIED_CARS[stock_platform]):
        assert add_on_params(platform, dsu_harness=True).to_dict() == expected.to_dict(), platform

  @parameterized.expand([(False, 0, []), (True, 2, [(ButtonType.gapAdjustCruise, True)])])
  def test_dsu_messages(self, dsu_harness, bus, button_events):
    car = SimulatedCar(add_on_params(CAR.TOYOTA_PRIUS, dsu_harness=dsu_harness))

    dsu_messages = [car.packer.make_can_msg("ACC_CONTROL", bus, {"DISTANCE": 1}),
                    car.packer.make_can_msg("PRE_COLLISION", bus, {"FORCE": -1000, "PRECOLLISION_ACTIVE": 1})]

    car.read(silent_messages=("ACC_CONTROL", "PRE_COLLISION"))
    CS = car.CI.update([(car.nanos, dsu_messages)])

    assert CS.canValid
    assert CS.stockAeb
    assert [(event.type, event.pressed) for event in CS.buttonEvents] == button_events

  @parameterized.expand([
    (CAR.TOYOTA_COROLLA, 0, CAR.TOYOTA_PRIUS, True, False),
    (CAR.TOYOTA_PRIUS, 0, CAR.TOYOTA_COROLLA, True, False),
    (CAR.TOYOTA_PRIUS, 0, CAR.TOYOTA_PRIUS, False, False),
    (CAR.TOYOTA_PRIUS, 0, CAR.TOYOTA_PRIUS, True, True),
    (CAR.TOYOTA_PRIUS_MODIFIED, 0, CAR.TOYOTA_PRIUS, True, True),
    (CAR.TOYOTA_PRIUS_MODIFIED, ToyotaFlags.SMART_DSU.value, CAR.TOYOTA_PRIUS, True, False),
  ])
  def test_setting(self, last_car, last_flags, candidate, saved, harness_found):
    params = Params()
    params.put("CarParamsPersistent", structs.CarParams(carFingerprint=last_car, flags=last_flags).to_bytes(), block=True)
    params.put_bool("ToyotaDSUBypass", saved, block=True)

    with recognize(candidate), mock.patch.object(messaging, "recv_one_retry", return_value=messaging.new_message("can", 1)):
      card = Car()

    assert bool(card.CP.flags & ToyotaFlags.DSU_HARNESS) == harness_found


class TestToyotaRadarFilter(OpenpilotTestCase):
  @parameterized.expand([
    (CAR.TOYOTA_CAMRY, False, True, [2], False),
    (CAR.TOYOTA_CAMRY, True, False, [2], False),
    (CAR.TOYOTA_CAMRY, True, True, [], True),
    (CAR.TOYOTA_CAMRY, True, True, [1], False),
    (CAR.TOYOTA_CAMRY, True, True, [2], True),
    (CAR.TOYOTA_CHR, True, True, [2], False),
  ])
  def test_acc_type(self, candidate, alpha_long, is_release, acc_types, faulted):
    CP = add_on_params(candidate, alpha_long, is_release=is_release, radar_filter=True)

    CI = car_helpers.interfaces[CP.carFingerprint](CP)

    # The copy has the layout of comma's ACC_CONTROL
    packer = CANPacker(CI.can_parsers[Bus.pt].dbc_name)

    copies = [(ACC_CONTROL_COPY_ADDRESS, packer.make_can_msg("ACC_CONTROL", 0, {"ACC_TYPE": acc_type})[1], 0) for acc_type in acc_types]

    assert CI.update([(1, copies)]).accFaulted == faulted

  # The filter holds the car's own ACC_CONTROL back
  def test_can_valid(self):
    car = SimulatedCar(add_on_params(CAR.TOYOTA_RAV4_TSS2_2022, alpha_long=True, radar_filter=True))

    for _ in range(200):
      CS = car.read(silent_messages=("ACC_CONTROL",))

    assert CS.canValid

  def test_car_params(self):
    for stock_platform in RADAR_FILTER_CAR:
      expected = add_on_params(stock_platform)
      expected.alphaLongitudinalAvailable = True
      expected.carFingerprint = MODIFIED_CARS[stock_platform]
      expected.flags |= ToyotaFlags.RADAR_FILTER.value

      expected_long = expected.copy()
      expected_long.autoResumeSng = True
      expected_long.openpilotLongitudinalControl = True
      expected_long.safetyConfigs[0].safetyParam &= ~ToyotaSafetyFlags.STOCK_LONGITUDINAL.value

      for platform in (stock_platform, MODIFIED_CARS[stock_platform]):
        assert add_on_params(platform, radar_filter=True).to_dict() == expected.to_dict(), platform
        assert add_on_params(platform, alpha_long=True, radar_filter=True).to_dict() == expected_long.to_dict(), platform

  def test_quiet_copy(self):
    car = SimulatedCar(add_on_params(CAR.TOYOTA_CAMRY, alpha_long=True, is_release=True, radar_filter=True))
    car.set_signals("ACC_CONTROL_COPY", ACC_TYPE=1)

    # The parser takes a second to learn how often a message comes
    car.run(110)

    for _ in range(40):
      CS = car.read(silent_messages=("ACC_CONTROL_COPY",))

    assert CS.canValid
    assert not CS.accFaulted


class TestToyotaSmartDSU(OpenpilotTestCase):
  def test_camry_release(self):
    CP = add_on_params(CAR.TOYOTA_CAMRY, alpha_long=True, is_release=True)

    assert add_on_params(CAR.TOYOTA_CAMRY, alpha_long=True, is_release=True, smart_dsu=True).to_dict() == CP.to_dict()

  # The SmartDSU holds the car's own ACC_CONTROL back, and how often its message comes depends on its software
  @parameterized.expand([(False, NEWER_SMART_DSU[1], 31), (True, OLDER_SMART_DSU, 880)])
  def test_can_valid(self, alpha_long, message, rate):
    car = SimulatedCar(add_on_params(CAR.TOYOTA_RAV4_TSS2_2022, alpha_long, smart_dsu=True))

    # It goes quiet after 2 s
    for frame in range(300):
      if frame < 200:
        count = (frame + 1) * rate // 100 - frame * rate // 100
      else:
        count = 0

      car.read(silent_messages=("ACC_CONTROL", "SDSU"))

      assert car.CI.update([(car.nanos, [message] * count)]).canValid, frame

  def test_car_params(self):
    for stock_platform in SMART_DSU_CAR:
      needs_alpha_long = stock_platform in RADAR_FILTER_CAR

      expected = add_on_params(stock_platform)
      expected.alphaLongitudinalAvailable = needs_alpha_long
      expected.carFingerprint = MODIFIED_CARS[stock_platform]
      expected.flags |= ToyotaFlags.SMART_DSU.value

      expected_long = expected.copy()
      expected_long.autoResumeSng = True
      expected_long.minEnableSpeed = -1.
      expected_long.openpilotLongitudinalControl = True
      expected_long.safetyConfigs[0].safetyParam &= ~ToyotaSafetyFlags.STOCK_LONGITUDINAL.value

      if not needs_alpha_long:
        expected = expected_long

      # The harness setting counts as off
      for platform in (stock_platform, MODIFIED_CARS[stock_platform]):
        for dsu_harness in (False, True):
          CP = add_on_params(platform, dsu_harness=dsu_harness, smart_dsu=True)
          CP_long = add_on_params(platform, alpha_long=True, dsu_harness=dsu_harness, smart_dsu=True)

          assert CP.to_dict() == expected.to_dict(), (platform, dsu_harness)
          assert CP_long.to_dict() == expected_long.to_dict(), (platform, dsu_harness)

  @parameterized.expand([
    (CAR.TOYOTA_HIGHLANDER, False, True),
    (CAR.TOYOTA_HIGHLANDER, True, False),
    (CAR.TOYOTA_PRIUS, True, True),
  ])
  def test_cruise_standstill(self, candidate, smart_dsu, standstill):
    car = SimulatedCar(add_on_params(candidate, smart_dsu=smart_dsu))
    car.set_signals("PCM_CRUISE", CRUISE_STATE=7)

    assert car.read().cruiseState.standstill == standstill

  # The lane keeping button of these cars is read as well
  def test_distance_button(self):
    car = SimulatedCar(add_on_params(CAR.TOYOTA_RAV4_TSS2_2022, smart_dsu=True))

    lkas_events = [(ButtonType.lkas, True), (ButtonType.lkas, False)]

    for pressed, button_events in ((1, [*lkas_events, (ButtonType.gapAdjustCruise, True)]), (1, []), (0, [(ButtonType.gapAdjustCruise, False)]), (0, [])):
      car.set_signals("LKAS_HUD", LDA_ON_MESSAGE=pressed)
      car.set_signals("SDSU", FD_BUTTON=pressed)

      assert [(event.type, event.pressed) for event in car.read().buttonEvents] == button_events, pressed

  def test_notice(self):
    params = Params()

    for index, (candidate, openpilot_enabled, message, notice) in enumerate((
      (CAR.TOYOTA_COROLLA, True, OLDER_SMART_DSU, True),
      (CAR.TOYOTA_COROLLA, True, NEWER_SMART_DSU[0], False),
      (CAR.TOYOTA_COROLLA, False, OLDER_SMART_DSU, False),
      (CAR.TOYOTA_RAV4_TSS2_2022, True, OLDER_SMART_DSU, False))):
      params.clear_all(ParamKeyFlag.CLEAR_ON_ONROAD_TRANSITION)
      params.put_bool("OpenpilotEnabledToggle", openpilot_enabled, block=True)

      CP = add_on_params(candidate, smart_dsu=True)

      CarInterface = car_helpers.interfaces[CP.carFingerprint]

      card = Car(CI=CarInterface(CP), RI=CarInterface.RadarInterface(CP))

      with mock.patch.object(selfdrived, "set_offroad_alert", wraps=selfdrived.set_offroad_alert) as set_offroad_alert:
        drive = selfdrived.SelfdriveD()

        for nanos in (1, 2):
          card.state_publish(card.CI.update([(nanos, [message])]), None)
          drive.step()

      assert set_offroad_alert.mock_calls.count(mock.call("Offroad_SmartDSUOutdated", True)) == notice, index
      assert (params.get("Offroad_SmartDSUOutdated") is not None) == notice, index

  def test_release(self):
    assert add_on_params(CAR.TOYOTA_RAV4, is_release=True, smart_dsu=True).openpilotLongitudinalControl

  def test_software(self):
    CP = add_on_params(CAR.TOYOTA_RAV4_TSS2_2022, smart_dsu=True)

    CI = car_helpers.interfaces[CP.carFingerprint](CP)

    # The older software is still known once its message goes quiet
    for nanos, (messages, outdated) in enumerate((([], False), ([NEWER_SMART_DSU[0]], False), ([NEWER_SMART_DSU[1]], False), ([OLDER_SMART_DSU], True),
                                                  ([], True)), start=1):
      CI.update([(nanos, messages)])

      assert CI.CS.fp_ret.smartDSUOutdated == outdated, nanos

  def test_torque_learning(self):
    assert learned_factor(CAR.TOYOTA_RAV4_TSS2_2022_MODIFIED, 5.) == learned_factor(CAR.TOYOTA_RAV4_TSS2_2022, 5.)


class TestToyotaUnpluggedDSU(OpenpilotTestCase):
  def test_can_valid(self):
    assert UnpluggedDSUCar(CAR.TOYOTA_PRIUS).read().canValid

  def test_car_params(self):
    for stock_platform in UNPLUGGED_DSU_CAR:
      expected = add_on_params(stock_platform, ecus=(Ecu.engine,), pre_collision=True)
      expected.autoResumeSng = True
      expected.carFingerprint = MODIFIED_CARS[stock_platform]
      expected.flags |= ToyotaFlags.UNPLUGGED_DSU.value
      expected.minEnableSpeed = -1.
      expected.openpilotLongitudinalControl = True
      expected.safetyConfigs[0].safetyParam &= ~ToyotaSafetyFlags.STOCK_LONGITUDINAL.value

      # The harness setting counts as off
      for platform in (stock_platform, MODIFIED_CARS[stock_platform]):
        for dsu_harness in (False, True):
          assert add_on_params(platform, dsu_harness=dsu_harness, ecus=(Ecu.engine,)).to_dict() == expected.to_dict(), (platform, dsu_harness)

  def test_cars(self):
    assert UNPLUGGED_DSU_CAR == {car for car in MODIFIED_CARS if not car.config.flags & (ToyotaFlags.NO_DSU | ToyotaFlags.UNSUPPORTED_DSU)}

  def test_cruise_standstill(self):
    car = UnpluggedDSUCar(CAR.TOYOTA_HIGHLANDER)
    car.set_signals("PCM_CRUISE", CRUISE_STATE=7)

    assert not car.read().cruiseState.standstill

  def test_docs(self):
    assert not get_params_for_docs(CAR.TOYOTA_PRIUS).flags & ToyotaFlags.UNPLUGGED_DSU

  @parameterized.expand([
    {"ecus": (Ecu.dsu, Ecu.engine)},
    {"ecus": (Ecu.engine,), "pre_collision": True},
    {"ecus": (Ecu.engine,), "smart_dsu": True},
  ])
  def test_dsu_present(self, signs):
    assert not add_on_params(CAR.TOYOTA_PRIUS, **signs).flags & ToyotaFlags.UNPLUGGED_DSU

  def test_dsu_returns(self):
    car = UnpluggedDSUCar(CAR.TOYOTA_PRIUS)
    car.set_signals("PRE_COLLISION", FORCE=-1000, PRECOLLISION_ACTIVE=1)

    # What openpilot sends comes back with 128 added to its bus
    own_message = CanData(PRE_COLLISION_ADDRESS, bytes.fromhex("0000000000008c"), 128)

    assert not car.CI.update([(car.nanos, [own_message])]).accFaulted
    assert sent_to(car.run(1), PRE_COLLISION_ADDRESS)

    CS = car.read(silent_messages=())

    assert CS.accFaulted
    assert not CS.stockAeb

    assert {message[1] for message in car.run(100)} == USUAL_ADDRESSES
    assert car.read().accFaulted

  def test_early_start(self):
    params = Params()

    pm = messaging.PubMaster(["carControl", "frogpilotToggles", "onroadEvents"])

    events = messaging.new_message("onroadEvents", 1)
    events.onroadEvents[0].name = "selfdriveInitializing"

    toggles = messaging.new_message("frogpilotToggles")
    toggles.frogpilotToggles.toggles = json.dumps({"lock_doors": False, "reverse_cruise_increase": False, "unlock_doors": False})

    messages = {
      "carControl": messaging.new_message("carControl").to_bytes(),
      "frogpilotToggles": toggles.to_bytes(),
      "onroadEvents": events.to_bytes(),
    }

    hyundai_params = car_helpers.interfaces[HYUNDAI.KIA_SORENTO].get_non_essential_params(HYUNDAI.KIA_SORENTO)
    smart_dsu_params = add_on_params(CAR.TOYOTA_COROLLA, smart_dsu=True)
    unplugged_params = add_on_params(CAR.TOYOTA_COROLLA, ecus=(Ecu.engine,))

    # The Hyundai has the same bit set in its own flags
    for case, car_params, openpilot_enabled, missing_service, starts in (
      ("another add-on", smart_dsu_params, True, None, False),
      ("another brand", hyundai_params, True, None, False),
      ("no controls", unplugged_params, True, "carControl", False),
      ("no toggles", unplugged_params, True, "frogpilotToggles", False),
      ("openpilot off", unplugged_params, False, None, False),
      ("unplugged DSU", unplugged_params, True, None, True)):
      params.put_bool("OpenpilotEnabledToggle", openpilot_enabled, block=True)

      CP = car_params.copy()

      CarInterface = car_helpers.interfaces[CP.carFingerprint]

      card = Car(CI=CarInterface(CP), RI=CarInterface.RadarInterface(CP))

      with mock.patch.object(card.CI, "apply", wraps=card.CI.apply) as apply, mock.patch.object(card.CI, "init") as init:
        for _ in range(3):
          for service, message in messages.items():
            if service != missing_service:
              pm.send(service, message)

          card.step()

      assert apply.call_count == 3 * starts, case
      assert init.call_count == starts, case

  def test_messages(self):
    # Its emergency braking light and warning are a silenced radar's
    silenced_car = SimulatedCar(add_on_params(CAR.TOYOTA_RAV4_TSS2_2022, alpha_long=True))

    pcs_hud = sent_to(silenced_car.run(101), PCS_HUD_ADDRESS)

    for candidate in UNPLUGGED_DSU_CAR:
      car = UnpluggedDSUCar(candidate)
      car.set_safety()

      expected = []
      if candidate != CAR.TOYOTA_PRIUS_V:
        expected += pcs_hud

      for message, frames, cars in UNPLUGGED_DSU_MESSAGES:
        if candidate in cars:
          expected += [(frame, *message) for frame in range(0, 101, frames)]

      sent = [message for message in car.run(101) if message[1] not in USUAL_ADDRESSES]

      assert sorted(sent) == sorted(expected), candidate
      assert not car.blocked(sent), candidate

  def test_other_add_on(self):
    sent = SimulatedCar(add_on_params(CAR.TOYOTA_PRIUS, smart_dsu=True)).run(1)

    assert {message[1] for message in sent} == USUAL_ADDRESSES
