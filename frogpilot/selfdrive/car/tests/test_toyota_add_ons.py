import json
import pytest

import cereal.messaging as messaging

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.common.params import ParamKeyType, Params
from openpilot.selfdrive.car import car_helpers, gen_empty_fingerprint
from openpilot.selfdrive.car.card import Car
from openpilot.selfdrive.car.toyota.values import CAR, DSU_HARNESS_CAR, MODIFIED_CARS, STATIC_DSU_MSGS, ToyotaFlags
from openpilot.selfdrive.car.vin import VIN_UNKNOWN
from openpilot.selfdrive.controls import controlsd
from openpilot.selfdrive.locationd.test.test_torqued import learned_factor
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda import Panda

from openpilot.frogpilot.selfdrive.car.tests.simulated_car import SimulatedCar
from openpilot.frogpilot.selfdrive.car.tests.test_toyota_pedal import ACC_CONTROL_ADDRESS, SMART_DSU_ADDRESS
from openpilot.opgm.selfdrive.car.tests.test_gm import PEDAL_SENSOR_ADDRESS, sent_to

ButtonType = car.CarState.ButtonEvent.Type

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
UNPLUGGED_DSU_CAR = {platform for platform in MODIFIED_CARS if not platform.config.flags & (ToyotaFlags.NO_DSU | ToyotaFlags.UNSUPPORTED_DSU)}

# In the newer software, the third byte holds a state and a counter, and the fourth a checksum
NEWER_SMART_DSU = [(SMART_DSU_ADDRESS, 0, dat, 0) for dat in (bytes((0, 0, 0, 1)), bytes((0, 0, 1, 0)))]
OLDER_SMART_DSU = (SMART_DSU_ADDRESS, 0, bytes(4), 0)


def add_on_params(mocker, candidate, alpha_long=False, dsu_harness=False, ecus=(), is_release=False, pedal=False, pre_collision=False, radar_filter=False,
                  smart_dsu=False):
  Params().put_bool("IsReleaseBranch", is_release)

  recognize(mocker, candidate, ecus, pedal, pre_collision, radar_filter, smart_dsu)

  return car_helpers.get_car(None, None, alpha_long, dsu_harness=dsu_harness)[1]


def car_interface(CP):
  CarInterface, CarController, CarState = car_helpers.interfaces[CP.carFingerprint]

  return CarInterface(CP, CarController, CarState)


def recognize(mocker, candidate, ecus=(), pedal=False, pre_collision=False, radar_filter=False, smart_dsu=False):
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

  car_fw = [car.CarParams.CarFw.new_message(ecu=ecu) for ecu in ecus]

  fingerprinted = (candidate, fingerprint, VIN_UNKNOWN, car_fw, car.CarParams.FingerprintSource.can, True)

  mocker.patch.object(car_helpers, "fingerprint", return_value=fingerprinted)


def update(CI, messages):
  return CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(messages)])


class UnpluggedDSUCar(SimulatedCar):
  def __init__(self, mocker, candidate):
    super().__init__(add_on_params(mocker, candidate, ecus=("engine",)))

  def read(self, other_messages=(), silent_messages=("PRE_COLLISION",)):
    return super().read(other_messages, silent_messages)


class TestToyotaAddOns:
  # A car with an add-on speeds up and leaves a stop the way the newer cars do
  @pytest.mark.parametrize("speed_kph", [0., 36.])
  def test_accel_command(self, speed_kph, mocker):
    commands = []
    for CP in (add_on_params(mocker, CAR.TOYOTA_PRIUS, dsu_harness=True), add_on_params(mocker, CAR.TOYOTA_PRIUS_TSS2)):
      toyota = SimulatedCar(CP)
      toyota.set_signals("ACC_CONTROL", ACC_TYPE=1)
      toyota.set_signals("PCM_CRUISE", CRUISE_STATE=8, GAS_RELEASED=1)
      toyota.set_speed(speed_kph)

      commands.append(sent_to(toyota.run(40, accel=0.5, long_control_state="pid"), ACC_CONTROL_ADDRESS))

    assert commands[0] == commands[1]

  def test_no_add_on(self, mocker):
    for platform in CAR:
      stock_platform = platform.removesuffix("_MODIFIED")

      CP = add_on_params(mocker, platform)

      assert CP.carFingerprint == platform
      assert (CP.minEnableSpeed > 0.) == (stock_platform in MIN_SPEED_CAR), platform
      assert CP.openpilotLongitudinalControl == (platform.config.flags & (ToyotaFlags.RADAR_ACC | ToyotaFlags.TSS2) == ToyotaFlags.TSS2), platform
      assert bool(add_on_params(mocker, platform, alpha_long=True).flags & ToyotaFlags.DISABLE_RADAR) == (stock_platform in RADAR_ACC_CAR), platform

      if platform not in DSU_HARNESS_CAR:
        assert add_on_params(mocker, platform, dsu_harness=True).to_dict() == CP.to_dict(), platform

      if stock_platform not in RADAR_FILTER_CAR:
        assert add_on_params(mocker, platform, radar_filter=True).to_dict() == CP.to_dict(), platform

      if stock_platform not in SMART_DSU_CAR:
        assert add_on_params(mocker, platform, smart_dsu=True).to_dict() == CP.to_dict(), platform

      if stock_platform not in UNPLUGGED_DSU_CAR:
        CP_with_dsu = add_on_params(mocker, platform, ecus=("engine",), pre_collision=True)

        assert add_on_params(mocker, platform, ecus=("engine",)).to_dict() == CP_with_dsu.to_dict(), platform

  def test_pedal(self, mocker):
    expected = add_on_params(mocker, CAR.TOYOTA_PRIUS, dsu_harness=True)
    expected.flags |= ToyotaFlags.HAS_PEDAL.value
    expected.safetyConfigs[0].safetyParam |= Panda.FLAG_TOYOTA_GAS_INTERCEPTOR

    assert add_on_params(mocker, CAR.TOYOTA_PRIUS, dsu_harness=True, pedal=True).to_dict() == expected.to_dict()


class TestToyotaDSUHarness:
  def test_car_params(self, mocker):
    for stock_platform in DSU_HARNESS_CAR & MODIFIED_CARS.keys():
      expected = add_on_params(mocker, stock_platform)
      expected.autoResumeSng = True
      expected.carFingerprint = MODIFIED_CARS[stock_platform]
      expected.flags |= ToyotaFlags.DSU_HARNESS.value
      expected.minEnableSpeed = -1.
      expected.openpilotLongitudinalControl = True
      expected.safetyConfigs[0].safetyParam &= ~Panda.FLAG_TOYOTA_STOCK_LONGITUDINAL

      for platform in (stock_platform, MODIFIED_CARS[stock_platform]):
        assert add_on_params(mocker, platform, dsu_harness=True).to_dict() == expected.to_dict(), platform

  @pytest.mark.parametrize("dsu_harness,bus,button_events", [(False, 0, []), (True, 2, [(ButtonType.gapAdjustCruise, True)])])
  def test_dsu_messages(self, dsu_harness, bus, button_events, mocker):
    toyota = SimulatedCar(add_on_params(mocker, CAR.TOYOTA_PRIUS, dsu_harness=dsu_harness))

    dsu_messages = [toyota.packer.make_can_msg("ACC_CONTROL", bus, {"DISTANCE": 1}),
                    toyota.packer.make_can_msg("PRE_COLLISION", bus, {"FORCE": -1000, "PRECOLLISION_ACTIVE": 1})]

    # Long enough that a message openpilot waits for on the wrong bus would show as a CAN error
    states = [toyota.read(other_messages=dsu_messages, silent_messages=("ACC_CONTROL", "PRE_COLLISION")) for _ in range(50)]

    assert states[-1].canValid
    assert states[-1].stockAeb
    assert [(event.type, event.pressed) for CS in states for event in CS.buttonEvents] == button_events

  @pytest.mark.parametrize("last_car,last_flags,candidate,saved,harness_found", [
    (CAR.TOYOTA_COROLLA, 0, CAR.TOYOTA_PRIUS, True, False),
    (CAR.TOYOTA_PRIUS, 0, CAR.TOYOTA_COROLLA, True, False),
    (CAR.TOYOTA_PRIUS, 0, CAR.TOYOTA_PRIUS, False, False),
    (CAR.TOYOTA_PRIUS, 0, CAR.TOYOTA_PRIUS, True, True),
    (CAR.TOYOTA_PRIUS_MODIFIED, 0, CAR.TOYOTA_PRIUS, True, True),
    (CAR.TOYOTA_PRIUS_MODIFIED, ToyotaFlags.SMART_DSU.value, CAR.TOYOTA_PRIUS, True, False),
  ])
  def test_setting(self, last_car, last_flags, candidate, saved, harness_found, mocker):
    params = Params()
    params.put("CarParamsPersistent", car.CarParams.new_message(carFingerprint=last_car, flags=last_flags).to_bytes())
    params.put_bool("ToyotaDSUBypass", saved)

    recognize(mocker, candidate)
    mocker.patch.object(messaging, "recv_one_retry", side_effect=[messaging.new_message("can", 1), messaging.new_message("pandaStates", 1)])

    assert bool(Car().CP.flags & ToyotaFlags.DSU_HARNESS) == harness_found


class TestToyotaRadarFilter:
  @pytest.mark.parametrize("candidate,alpha_long,is_release,acc_types,faulted", [
    (CAR.TOYOTA_CAMRY, False, True, [2], False),
    (CAR.TOYOTA_CAMRY, True, False, [2], False),
    (CAR.TOYOTA_CAMRY, True, True, [], True),
    (CAR.TOYOTA_CAMRY, True, True, [1], False),
    (CAR.TOYOTA_CAMRY, True, True, [2], True),
    (CAR.TOYOTA_CHR, True, True, [2], False),
  ])
  def test_acc_type(self, candidate, alpha_long, is_release, acc_types, faulted, mocker):
    CI = car_interface(add_on_params(mocker, candidate, alpha_long, is_release=is_release, radar_filter=True))

    # The copy has the layout of comma's ACC_CONTROL
    packer = CANPacker(CI.cp.dbc_name)

    copies = [(ACC_CONTROL_COPY_ADDRESS, 0, packer.make_can_msg("ACC_CONTROL", 0, {"ACC_TYPE": acc_type})[2], 0) for acc_type in acc_types]

    assert update(CI, copies).accFaulted == faulted

  # The filter holds the car's own ACC_CONTROL back
  def test_can_valid(self, mocker):
    toyota = SimulatedCar(add_on_params(mocker, CAR.TOYOTA_RAV4_TSS2_2022, alpha_long=True, radar_filter=True))

    assert all(toyota.read(silent_messages=("ACC_CONTROL",)).canValid for _ in range(50))

  def test_car_params(self, mocker):
    for stock_platform in RADAR_FILTER_CAR:
      expected = add_on_params(mocker, stock_platform)
      expected.carFingerprint = MODIFIED_CARS[stock_platform]
      expected.experimentalLongitudinalAvailable = True
      expected.flags |= ToyotaFlags.RADAR_CAN_FILTER.value | ToyotaFlags.SMART_DSU.value

      expected_long = expected.copy()
      expected_long.autoResumeSng = True
      expected_long.openpilotLongitudinalControl = True
      expected_long.safetyConfigs[0].safetyParam &= ~Panda.FLAG_TOYOTA_STOCK_LONGITUDINAL

      for platform in (stock_platform, MODIFIED_CARS[stock_platform]):
        assert add_on_params(mocker, platform, radar_filter=True).to_dict() == expected.to_dict(), platform
        assert add_on_params(mocker, platform, alpha_long=True, radar_filter=True).to_dict() == expected_long.to_dict(), platform

  def test_quiet_copy(self, mocker):
    toyota = SimulatedCar(add_on_params(mocker, CAR.TOYOTA_CAMRY, alpha_long=True, is_release=True, radar_filter=True))
    toyota.set_signals("ACC_CONTROL_COPY", ACC_TYPE=1)
    toyota.read()

    for _ in range(40):
      CS = toyota.read(silent_messages=("ACC_CONTROL_COPY",))

    assert CS.canValid
    assert not CS.accFaulted


class TestToyotaSmartDSU:
  def test_camry_release(self, mocker):
    CP = add_on_params(mocker, CAR.TOYOTA_CAMRY, alpha_long=True, is_release=True)

    assert add_on_params(mocker, CAR.TOYOTA_CAMRY, alpha_long=True, is_release=True, smart_dsu=True).to_dict() == CP.to_dict()

  # The SmartDSU holds the car's own ACC_CONTROL back, and how often its message comes depends on its software
  @pytest.mark.parametrize("alpha_long,message,rate", [(False, NEWER_SMART_DSU[1], 31), (True, OLDER_SMART_DSU, 880)])
  def test_can_valid(self, alpha_long, message, rate, mocker):
    toyota = SimulatedCar(add_on_params(mocker, CAR.TOYOTA_RAV4_TSS2_2022, alpha_long, smart_dsu=True))

    # It goes quiet after 2 s
    for frame in range(300):
      if frame < 200:
        count = (frame + 1) * rate // 100 - frame * rate // 100
      else:
        count = 0

      assert toyota.read(other_messages=[message] * count, silent_messages=("ACC_CONTROL", "SDSU")).canValid, frame

  def test_car_params(self, mocker):
    for stock_platform in SMART_DSU_CAR:
      needs_alpha_long = stock_platform in RADAR_FILTER_CAR

      expected = add_on_params(mocker, stock_platform)
      expected.carFingerprint = MODIFIED_CARS[stock_platform]
      expected.experimentalLongitudinalAvailable = needs_alpha_long
      expected.flags |= ToyotaFlags.SMART_DSU.value

      expected_long = expected.copy()
      expected_long.autoResumeSng = True
      expected_long.minEnableSpeed = -1.
      expected_long.openpilotLongitudinalControl = True
      expected_long.safetyConfigs[0].safetyParam &= ~Panda.FLAG_TOYOTA_STOCK_LONGITUDINAL

      if not needs_alpha_long:
        expected = expected_long

      # The harness setting counts as off
      for platform in (stock_platform, MODIFIED_CARS[stock_platform]):
        for dsu_harness in (False, True):
          CP = add_on_params(mocker, platform, dsu_harness=dsu_harness, smart_dsu=True)
          CP_long = add_on_params(mocker, platform, alpha_long=True, dsu_harness=dsu_harness, smart_dsu=True)

          assert CP.to_dict() == expected.to_dict(), (platform, dsu_harness)
          assert CP_long.to_dict() == expected_long.to_dict(), (platform, dsu_harness)

  @pytest.mark.parametrize("candidate,standstill", [(CAR.TOYOTA_HIGHLANDER, False), (CAR.TOYOTA_PRIUS, True)])
  def test_cruise_standstill(self, candidate, standstill, mocker):
    toyota = SimulatedCar(add_on_params(mocker, candidate, smart_dsu=True))
    toyota.set_signals("PCM_CRUISE", CRUISE_STATE=7)

    assert toyota.read().cruiseState.standstill == standstill

  def test_distance_button(self, mocker):
    toyota = SimulatedCar(add_on_params(mocker, CAR.TOYOTA_RAV4_TSS2_2022, smart_dsu=True))

    for pressed, button_events in ((1, [(ButtonType.gapAdjustCruise, True)]), (1, []), (0, [(ButtonType.gapAdjustCruise, False)]), (0, [])):
      toyota.set_signals("SDSU", FD_BUTTON=pressed)

      assert [(event.type, event.pressed) for event in toyota.read().buttonEvents] == button_events, pressed

  def test_notice(self, mocker):
    params = Params()

    set_offroad_alert = mocker.spy(controlsd, "set_offroad_alert")

    for index, (candidate, openpilot_enabled, message, notice) in enumerate((
      (CAR.TOYOTA_COROLLA, True, OLDER_SMART_DSU, True),
      (CAR.TOYOTA_COROLLA, True, NEWER_SMART_DSU[0], False),
      (CAR.TOYOTA_COROLLA, False, OLDER_SMART_DSU, False),
      (CAR.TOYOTA_RAV4_TSS2_2022, True, OLDER_SMART_DSU, False))):
      params.clear_all(ParamKeyType.CLEAR_ON_ONROAD_TRANSITION)
      params.put_bool("OpenpilotEnabledToggle", openpilot_enabled)

      set_offroad_alert.reset_mock()

      card = Car(CI=car_interface(add_on_params(mocker, candidate, smart_dsu=True)))
      controls = controlsd.Controls()

      for _ in range(2):
        card.state_publish(update(card.CI, [message]))
        controls.step()

      assert set_offroad_alert.mock_calls.count(mocker.call("Offroad_SmartDSUOutdated", True)) == notice, index
      assert (params.get("Offroad_SmartDSUOutdated") is not None) == notice, index

  def test_release(self, mocker):
    assert add_on_params(mocker, CAR.TOYOTA_RAV4, is_release=True, smart_dsu=True).openpilotLongitudinalControl

  def test_software(self, mocker):
    CI = car_interface(add_on_params(mocker, CAR.TOYOTA_RAV4_TSS2_2022, smart_dsu=True))

    # The older software is still known once its message goes quiet
    for step, (messages, outdated) in enumerate((([], False), ([NEWER_SMART_DSU[0]], False), ([NEWER_SMART_DSU[1]], False), ([OLDER_SMART_DSU], True),
                                                 ([], True))):
      update(CI, messages)

      assert CI.CS.fp_ret.smartDSUOutdated == outdated, step

  def test_torque_learning(self):
    assert learned_factor(CAR.TOYOTA_RAV4_TSS2_2022_MODIFIED, 5.) == learned_factor(CAR.TOYOTA_RAV4_TSS2_2022, 5.)


class TestToyotaUnpluggedDSU:
  def test_can_valid(self, mocker):
    toyota = UnpluggedDSUCar(mocker, CAR.TOYOTA_PRIUS)

    assert all(toyota.read().canValid for _ in range(50))

  def test_car_params(self, mocker):
    for stock_platform in UNPLUGGED_DSU_CAR:
      expected = add_on_params(mocker, stock_platform, ecus=("engine",), pre_collision=True)
      expected.autoResumeSng = True
      expected.carFingerprint = MODIFIED_CARS[stock_platform]
      expected.enableDsu = True
      expected.minEnableSpeed = -1.
      expected.openpilotLongitudinalControl = True
      expected.safetyConfigs[0].safetyParam &= ~Panda.FLAG_TOYOTA_STOCK_LONGITUDINAL

      # The harness setting counts as off
      for platform in (stock_platform, MODIFIED_CARS[stock_platform]):
        for dsu_harness in (False, True):
          assert add_on_params(mocker, platform, dsu_harness=dsu_harness, ecus=("engine",)).to_dict() == expected.to_dict(), (platform, dsu_harness)

  def test_cars(self):
    assert {platform.removesuffix("_MODIFIED") for _, platforms, *_ in STATIC_DSU_MSGS for platform in platforms} == UNPLUGGED_DSU_CAR

  @pytest.mark.parametrize("signs", [
    {"ecus": ("dsu", "engine")},
    {"ecus": ("engine",), "pre_collision": True},
    {"ecus": ("engine",), "smart_dsu": True},
  ])
  def test_dsu_present(self, signs, mocker):
    assert not add_on_params(mocker, CAR.TOYOTA_PRIUS, **signs).enableDsu

  def test_dsu_returns(self, mocker):
    toyota = UnpluggedDSUCar(mocker, CAR.TOYOTA_PRIUS)
    toyota.set_signals("PRE_COLLISION", FORCE=-1000, PRECOLLISION_ACTIVE=1)

    # What openpilot sends comes back with 128 added to its bus
    own_message = (PRE_COLLISION_ADDRESS, 0, bytes.fromhex("0000000000008c"), 128)

    assert not toyota.read(other_messages=[own_message]).accFaulted
    assert sent_to(toyota.run(1), PRE_COLLISION_ADDRESS)

    CS = toyota.read(silent_messages=())

    assert CS.accFaulted
    assert not CS.stockAeb

    assert {message[1] for message in toyota.run(100)} == USUAL_ADDRESSES
    assert toyota.read().accFaulted

  def test_early_start(self, mocker):
    params = Params()

    pm = messaging.PubMaster(["carControl", "frogpilotToggles", "onroadEvents"])

    events = messaging.new_message("onroadEvents", 1)
    events.onroadEvents[0].name = "controlsInitializing"

    toggles = messaging.new_message("frogpilotToggles")
    toggles.frogpilotToggles.toggles = json.dumps({"lock_doors": False, "reverse_cruise_increase": False, "unlock_doors": False})

    messages = {
      "carControl": messaging.new_message("carControl").to_bytes(),
      "frogpilotToggles": toggles.to_bytes(),
      "onroadEvents": events.to_bytes(),
    }

    smart_dsu_params = add_on_params(mocker, CAR.TOYOTA_COROLLA, smart_dsu=True)
    unplugged_params = add_on_params(mocker, CAR.TOYOTA_COROLLA, ecus=("engine",))

    for case, car_params, openpilot_enabled, missing_service, starts in (
      ("another add-on", smart_dsu_params, True, None, False),
      ("no controls", unplugged_params, True, "carControl", False),
      ("no toggles", unplugged_params, True, "frogpilotToggles", False),
      ("openpilot off", unplugged_params, False, None, False),
      ("unplugged DSU", unplugged_params, True, None, True)):
      params.put_bool("OpenpilotEnabledToggle", openpilot_enabled)

      card = Car(CI=car_interface(car_params.copy()))

      apply = mocker.spy(card.CI, "apply")
      init = mocker.patch.object(card.CI, "init")

      for _ in range(3):
        for service, message in messages.items():
          if service != missing_service:
            pm.send(service, message)

        card.step()

      assert apply.call_count == 3 * starts, case
      assert init.call_count == starts, case

  def test_messages(self, mocker):
    # Its emergency braking light and warning are a silenced radar's
    silenced_car = SimulatedCar(add_on_params(mocker, CAR.TOYOTA_RAV4_TSS2_2022, alpha_long=True))

    pcs_hud = sent_to(silenced_car.run(101), PCS_HUD_ADDRESS)

    for candidate in UNPLUGGED_DSU_CAR:
      toyota = UnpluggedDSUCar(mocker, candidate)
      toyota.set_safety()

      expected = []
      if candidate != CAR.TOYOTA_PRIUS_V:
        expected += pcs_hud

      for address, cars, bus, frames, dat in STATIC_DSU_MSGS:
        if candidate in cars:
          expected += [(frame, address, dat, bus) for frame in range(0, 101, frames)]

      sent = [message for message in toyota.run(101) if message[1] not in USUAL_ADDRESSES]

      assert sorted(sent) == sorted(expected), candidate
      assert not toyota.blocked(sent), candidate

  def test_other_add_on(self, mocker):
    sent = SimulatedCar(add_on_params(mocker, CAR.TOYOTA_PRIUS, smart_dsu=True)).run(1)

    assert {message[1] for message in sent} == USUAL_ADDRESSES
