import pytest
import re

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.car_helpers import get_car
from openpilot.selfdrive.car.fw_versions import match_fw_to_car
from openpilot.selfdrive.car.honda.carcontroller import CarController
from openpilot.selfdrive.car.honda.carstate import CarState, get_can_messages
from openpilot.selfdrive.car.honda.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.honda.hondacan import CanBus, create_brake_command
from openpilot.selfdrive.car.honda.interface import CarInterface
from openpilot.selfdrive.car.honda.radar_interface import RadarInterface
from openpilot.selfdrive.car.honda.values import CAR, DBC, CruiseButtons, HondaFlags, HONDA_BOSCH_RADARLESS
from openpilot.selfdrive.car.vin import VIN_UNKNOWN
from openpilot.selfdrive.controls.lib.events import get_display_speed
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda import Panda
from parameterized import parameterized

HONDA_FW_VERSION_RE = br"[A-Z0-9]{5}(-|,)[A-Z0-9]{3}(-|,)[A-Z0-9]{4}(\x00){2}$"

STEER_STATUSES = {"NORMAL": 0, "TJA_LOW_SPEED_LOCKOUT": 1, "LOW_SPEED_LOCKOUT": 3, "NO_TORQUE_ALERT_2": 4}


class TestHondaFingerprint:
  def test_fw_version_format(self):
    # Asserts all FW versions follow an expected format
    for fw_by_ecu in FW_VERSIONS.values():
      for fws in fw_by_ecu.values():
        for fw in fws:
          assert re.match(HONDA_FW_VERSION_RE, fw) is not None, fw

  # FrogPilot variables
  def test_city_radar(self):
    car_fw = [car.CarParams.CarFw(address=0x18dab0f1, brand="honda", fwVersion=b"8S102-T14-P020\x00\x00")]

    assert match_fw_to_car(car_fw, VIN_UNKNOWN, log=False) == (True, {CAR.HONDA_CITY_7G_MMR})

  @parameterized.expand([(b"39990-TRW-A020\x00\x00", True), (b"39990,TRW,A020\x00\x00", False)])
  def test_clarity_firmware(self, eps_version, factory_eps):
    parts = ((0x18da30f1, "eps", eps_version), (0x18da53f1, "srs", b"77959-TRW-A210\x00\x00"), (0x18da28f1, "vsa", b"57114-TRW-A010\x00\x00"))

    car_fw = [car.CarParams.CarFw(address=address, brand="honda", ecu=ecu, fwVersion=version) for address, ecu, version in parts]

    Params().put_bool("IsReleaseBranch", True)
    CP = CarInterface.get_params(CAR.HONDA_CLARITY, gen_empty_fingerprint(), car_fw, docs=False, experimental_long=False)

    assert match_fw_to_car(car_fw, VIN_UNKNOWN, log=False) == (True, {CAR.HONDA_CLARITY})
    assert CP.dashcamOnly == (not factory_eps)


class TestHondaAltRadar:
  @parameterized.expand([(CAR.ACURA_RDX_3G, CV.KPH_TO_MS), (CAR.HONDA_CRV_6G, CV.MPH_TO_MS), (CAR.HONDA_ODYSSEY_5G_MMR, CV.MPH_TO_MS)])
  def test_set_speed(self, candidate, unit):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])

    can = [packer.make_can_msg("ACC_HUD", CanBus(CP).pt, {"CRUISE_SPEED": 60}),
           packer.make_can_msg("CAR_SPEED", CanBus(CP).pt, {"IMPERIAL_UNIT": 1})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.cruiseState.speed == pytest.approx(60 * unit)

  @parameterized.expand([
    (CAR.ACURA_MDX_4G, False, "NO_TORQUE_ALERT_2", 90, True),
    (CAR.ACURA_MDX_4G, False, "TJA_LOW_SPEED_LOCKOUT", 90, False),
    (CAR.HONDA_ODYSSEY_5G_MMR, False, "LOW_SPEED_LOCKOUT", 30, False),
    (CAR.HONDA_ODYSSEY_5G_MMR, False, "LOW_SPEED_LOCKOUT", 90, True),
    (CAR.HONDA_ODYSSEY_5G_MMR, False, "NORMAL", 90, False),
    (CAR.HONDA_ODYSSEY_5G_MMR, True, "LOW_SPEED_LOCKOUT", 30, True),
  ])
  def test_steer_fault(self, candidate, experimental_long, steer_status, speed, fault):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=experimental_long)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])

    CI.update(car.CarControl.new_message(), [])
    wheel_speeds = {f"WHEEL_SPEED_{wheel}": speed for wheel in ("FL", "FR", "RL", "RR")}
    can = [packer.make_can_msg("STEER_STATUS", CanBus(CP).pt, {"COUNTER": 1, "STEER_STATUS": STEER_STATUSES[steer_status]}),
           packer.make_can_msg("WHEEL_SPEEDS", CanBus(CP).pt, wheel_speeds)]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.steerFaultTemporary == fault
    assert not CS.steerFaultPermanent


class TestHondaBoschLong:
  @parameterized.expand([
    (CAR.HONDA_ACCORD, {}, -0.5, 0.5, -0.5),
    (CAR.HONDA_ACCORD, {0x184: 8}, 0., 0.5, 0.),
    (CAR.HONDA_ACCORD, {0x184: 8}, -0.04, 0.5, -0.42),
    (CAR.HONDA_ACCORD, {0x184: 8}, -2., 0.5, -2.),
    (CAR.HONDA_ACCORD, {0x184: 8}, -0.5, 2., -0.75),
    (CAR.HONDA_CRV_HYBRID, {0x184: 8}, -0.5, 0.5, -0.5),
  ])
  def test_full_stop(self, candidate, addresses, accel, v_ego, sent):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1] = addresses

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=True)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    CI.CS.out = car.CarState.new_message(vEgo=v_ego)
    parser = CANParser(DBC[candidate]["pt"], [("ACC_CONTROL", 0)], CanBus(CP).pt)

    CC = car.CarControl.new_message(enabled=True, longActive=True)
    CC.actuators.accel = accel
    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert parser.vl["ACC_CONTROL"]["ACCEL_COMMAND"] == pytest.approx(sent)
    assert parser.vl["ACC_CONTROL"]["BRAKE_REQUEST"] == (sent < 0.)


class TestHondaBrakeFault:
  def test_brake_module(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1] = {0x1BE: 3}

    CP = CarInterface.get_params(CAR.ACURA_MDX_4G, fingerprint, [], docs=False, experimental_long=True)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CAR.ACURA_MDX_4G]["pt"])

    assert "STANDSTILL" not in dict(get_can_messages(CP, CI.CS.gearbox_msg))

    can = [packer.make_can_msg("BRAKE_MODULE", CanBus(CP).pt, {"CRUISE_FAULT": 1})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.accFaulted

  @parameterized.expand([
    (CAR.ACURA_MDX_4G, {}, "STANDSTILL"),
    (CAR.HONDA_ACCORD, {}, "STANDSTILL"),
    (CAR.HONDA_ACCORD, {0x184: 8}, "HYBRID_BRAKE_ERROR"),
  ])
  def test_message(self, candidate, addresses, fault_message):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1] = addresses

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=True)
    packer = CANPacker(DBC[candidate]["pt"])

    for message in ("HYBRID_BRAKE_ERROR", "STANDSTILL"):
      for signal in ("BRAKE_ERROR_1", "BRAKE_ERROR_2"):
        CI = CarInterface(CP, CarController, CarState)
        CI.update(car.CarControl.new_message(), [])

        CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg(message, 1, {signal: 1})])])

        assert CS.accFaulted == (message == fault_message), (message, signal)


class TestHondaBrakeMessage:
  @parameterized.expand([(CAR.ACURA_ADX, 0), (CAR.ACURA_MDX_4G, 1)])
  def test_detected(self, candidate, bus):
    fingerprint = gen_empty_fingerprint()
    fingerprint[bus] = {0x1BE: 3}

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=False)

    assert CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HONDA_ALT_BRAKE


class TestHondaCancel:
  @parameterized.expand([
    (CAR.HONDA_CIVIC_2022, 0, 255),
    (CAR.HONDA_CIVIC_2022, 100, 62),
    (CAR.HONDA_CIVIC_2022, 255, 255),
    (CAR.HONDA_PILOT, 100, 255),
  ])
  def test_set_speed(self, candidate, set_speed, shown):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=True)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])
    parser = CANParser(DBC[candidate]["pt"], [("ACC_HUD", 0)], CanBus(CP).pt)

    can = [packer.make_can_msg("CAR_SPEED", CanBus(CP).pt, {"IMPERIAL_UNIT": 1})]
    CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    CC = car.CarControl.new_message()
    CC.hudControl.setSpeed = set_speed * CV.KPH_TO_MS
    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert parser.vl["ACC_HUD"]["CRUISE_SPEED"] == shown


class TestHondaCanfd:
  def test_lane_lines(self):
    CP = CarInterface.get_params(CAR.HONDA_PILOT_4G, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    parser = CANParser(DBC[CAR.HONDA_PILOT_4G]["pt"], [("LKAS_HUD", 0)], CanBus(CP).pt)

    CC = car.CarControl.new_message()
    CC.hudControl.lanesVisible = True
    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert (parser.vl["LKAS_HUD"]["DASHED_LANES"], parser.vl["LKAS_HUD"]["LANE_LINES"]) == (1, 3)

  def test_longitudinal_unavailable(self):
    CP = CarInterface.get_params(CAR.HONDA_PILOT_4G, gen_empty_fingerprint(), [], docs=False, experimental_long=True)

    assert not CP.openpilotLongitudinalControl

  # The comma 3's CAN FD kit puts the car on its second panda, which starts at bus 4
  @parameterized.expand([(0, ["hondaBosch"]), (4, ["noOutput", "hondaBosch"])])
  def test_panda(self, bus, safety_models):
    fingerprint = gen_empty_fingerprint()
    fingerprint[bus] = {0x1BE: 3}

    CP = CarInterface.get_params(CAR.HONDA_PILOT_4G, fingerprint, [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    parser = CANParser(DBC[CAR.HONDA_PILOT_4G]["pt"], [("STEERING_CONTROL", 0)], bus)

    assert [config.safetyModel for config in CP.safetyConfigs] == safety_models
    assert CP.safetyConfigs[-1].safetyParam == Panda.FLAG_HONDA_ALT_BRAKE | Panda.FLAG_HONDA_BOSCH_CANFD

    messages = set()
    for lat_active in (True, False):
      CC = car.CarControl.new_message(latActive=lat_active)
      CC.actuators.steer = 1.
      CC.cruiseControl.cancel = True
      _, sends = CI.apply(CC.as_reader(), 0)
      messages |= {(address, sent_bus) for address, _, _, sent_bus in sends}
      parser.update_strings([can_list_to_can_capnp(sends)])

      assert (parser.vl["STEERING_CONTROL"]["STEER_TORQUE"] != 0) == lat_active
      assert parser.vl["STEERING_CONTROL"]["STEER_TORQUE_REQUEST"] == lat_active

    # The only messages the panda lets through on these cars
    assert messages == {(0xE4, bus), (0x296, bus), (0x33D, bus)}

  def test_steering_pressed(self):
    CP = CarInterface.get_params(CAR.HONDA_ACCORD_11G, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CAR.HONDA_ACCORD_11G]["pt"])

    can = [packer.make_can_msg("STEER_STATUS", CanBus(CP).pt, {"STEER_TORQUE_SENSOR": 800})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.steeringPressed


class TestHondaCruiseFault:
  def test_bosch_stock_acc(self):
    CP = CarInterface.get_params(CAR.HONDA_ACCORD, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    packer = CANPacker(DBC[CAR.HONDA_ACCORD]["pt"])

    for acc_faulted, acc_problem, fcm_problem, fault in (
      (1, 0, 0, False),  # radar starting up
      (1, 1, 0, True),
      (1, 0, 1, True),
      (0, 1, 1, False),
    ):
      CI = CarInterface(CP, CarController, CarState)
      can = [
        packer.make_can_msg("ACC_CONTROL", CanBus(CP).pt, {"ACC_FAULTED": acc_faulted}),
        packer.make_can_msg("ACC_HUD", CanBus(CP).pt, {"ACC_PROBLEM": acc_problem, "FCM_PROBLEM": fcm_problem}),
      ]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

      assert CS.accFaulted == fault, (acc_faulted, acc_problem, fcm_problem)


class TestHondaDistanceBars:
  def test_shown(self):
    CP = CarInterface.get_params(CAR.HONDA_ACCORD, gen_empty_fingerprint(), [], docs=False, experimental_long=True)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    parser = CANParser(DBC[CAR.HONDA_ACCORD]["pt"], [("ACC_HUD", 0)], CanBus(CP).pt)

    CC = car.CarControl.new_message()
    CC.hudControl.leadDistanceBars = 3
    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert parser.vl["ACC_HUD"]["HUD_DISTANCE"] == 3


class TestHondaGear:
  @parameterized.expand([(CAR.ACURA_RDX,), (CAR.HONDA_CRV_SA,)])
  def test_gearbox_message(self, candidate):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = {0x17C: 8, 0x188: 6}

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    address, _, _, _ = CANPacker(DBC[candidate]["pt"]).make_can_msg(CI.CS.gearbox_msg, 0, {})

    assert address == 0x188
    assert CP.transmissionType != "manual"

  @parameterized.expand([(CAR.HONDA_CIVIC_2022, "SCM_FEEDBACK"), (CAR.HONDA_FIT, "SCM_BUTTONS")])
  def test_manual(self, candidate, reverse_light_message):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = {0x17C: 8}

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])

    # Without a gear message, waiting for one keeps openpilot from turning on
    assert not any(name.startswith("GEARBOX") for name, _ in get_can_messages(CP, CI.CS.gearbox_msg))

    for reverse_light, gear in ((0, "drive"), (1, "reverse")):
      can = [packer.make_can_msg(reverse_light_message, CanBus(CP).pt, {"REVERSE_LIGHT": reverse_light})]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

      assert CS.gearShifter == gear

  @parameterized.expand([
    (CAR.HONDA_ACCORD, (), "GEARBOX", 8),
    (CAR.HONDA_ACCORD, (0x191,), "GEARBOX_15T", 2),
    (CAR.HONDA_CIVIC_2022, (0x191, 0x1A3), "GEARBOX", 2),
    (CAR.HONDA_CIVIC_2022, (0x1A3,), "GEARBOX_ALT", 8),
    (CAR.HONDA_CRV_6G, (0x191,), "GEARBOX_CVT", 2),
    (CAR.HONDA_CRV_6G, (0x1A3,), "GEARBOX_AUTO", 2),
  ])
  def test_shifter(self, candidate, addresses, gear_message, reverse):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = fingerprint[1] = dict.fromkeys(addresses, 8)

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])

    can = [packer.make_can_msg(gear_message, CanBus(CP).pt, {"GEAR_SHIFTER": reverse})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.gearShifter == "reverse"


class TestHondaIntegra:
  def test_no_engine_data(self):
    CP = CarInterface.get_params(CAR.ACURA_INTEGRA, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CAR.ACURA_INTEGRA]["pt"])
    wheel_speeds = {f"WHEEL_SPEED_{wheel}": 3.6 for wheel in ("FL", "FR", "RL", "RR")}

    assert CP.safetyConfigs[-1].safetyParam == Panda.FLAG_HONDA_RADARLESS | Panda.FLAG_HONDA_NO_ENGINE_DATA
    assert "ENGINE_DATA" not in dict(get_can_messages(CP, CI.CS.gearbox_msg))

    # WHEELS_MOVING drops out for up to 11 messages at a crawl, and two messages can come in one update
    for i, (wheels_moving, standstill) in enumerate((((0,), True), ((1, 0), False), *[((0,), False)] * 10, ((0,), True))):
      can = [packer.make_can_msg("STANDSTILL", 0, {"WHEELS_MOVING": moving}) for moving in wheels_moving]
      can.append(packer.make_can_msg("WHEEL_SPEEDS", 0, wheel_speeds))
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

      assert CS.standstill == standstill, i

    assert CS.vEgoRaw == pytest.approx(1., abs=0.01)


class TestHondaLaneLines:
  @parameterized.expand([
    (CAR.HONDA_CIVIC_2022, True, True, "NORMAL", 1, 1),
    (CAR.HONDA_INSIGHT, False, False, "NORMAL", 0, 0),
    (CAR.HONDA_INSIGHT, True, False, "NORMAL", 1, 0),
    (CAR.HONDA_INSIGHT, True, True, "LOW_SPEED_LOCKOUT", 1, 0),
    (CAR.HONDA_INSIGHT, True, True, "NORMAL", 0, 1),
  ])
  def test_shown(self, candidate, lanes_visible, lat_active, steer_status, dashed_lanes, solid_lanes):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])
    parser = CANParser(DBC[candidate]["pt"], [("LKAS_HUD", 0)], 0)

    can = [packer.make_can_msg("STEER_STATUS", CanBus(CP).pt, {"STEER_STATUS": STEER_STATUSES[steer_status]})]
    CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    CC = car.CarControl.new_message(latActive=lat_active)
    CC.hudControl.lanesVisible = lanes_visible
    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert (parser.vl["LKAS_HUD"]["DASHED_LANES"], parser.vl["LKAS_HUD"]["SOLID_LANES"]) == (dashed_lanes, solid_lanes)


class TestHondaLkasSetting:
  @pytest.mark.parametrize("candidate, experimental_long, refused", [
    (CAR.ACURA_TLX_2G, False, False),
    (CAR.HONDA_CITY_7G, False, True),
    (CAR.HONDA_CIVIC_2022, False, True),
    (CAR.HONDA_CIVIC_2022, True, False),
    (CAR.HONDA_ODYSSEY_RC5, False, True),
  ])
  def test_stock_lane_keeping_on(self, candidate, experimental_long, refused):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=experimental_long)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])

    for ready, expected in ((0, False), (1, refused)):
      for _ in range(2):
        can = [packer.make_can_msg("LKAS_HUD", CanBus(CP).camera, {"LKAS_READY": ready})]
        CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

      assert (car.CarEvent.EventName.invalidAutosteerSetting in [event.name for event in CS.events]) == expected


class TestHondaMinEnableSpeed:
  @parameterized.expand([(CAR.HONDA_ODYSSEY, "26 mph"), (CAR.HONDA_ODYSSEY_TWN, "19 mph")])
  def test_alert(self, candidate, min_enable_speed):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)

    assert get_display_speed(CP.minEnableSpeed, metric=False) == min_enable_speed

  @parameterized.expand([
    ({0x17C: 8}, False, 25.51 * CV.MPH_TO_MS),
    ({0x17C: 8}, True, -1.),
    ({0x17C: 8, 0x191: 8}, False, -1.),
  ])
  def test_manual(self, addresses, experimental_long, min_enable_speed):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = addresses

    CP = CarInterface.get_params(CAR.HONDA_CIVIC_2022, fingerprint, [], docs=False, experimental_long=experimental_long)

    assert CP.minEnableSpeed == pytest.approx(min_enable_speed)

  def test_fit(self):
    CP = CarInterface.get_params(CAR.HONDA_FIT_4G, gen_empty_fingerprint(), [], docs=False, experimental_long=False)

    assert CP.minEnableSpeed == pytest.approx(30 * CV.KPH_TO_MS)

  @parameterized.expand([(CAR.ACURA_RLX, True), (CAR.HONDA_CIVIC, True), (CAR.HONDA_CLARITY, True), (CAR.HONDA_ODYSSEY_TWN, False)])
  def test_stop_and_go_nidec(self, candidate, stop_and_go):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)

    assert CP.autoResumeSng == stop_and_go
    assert (CP.minEnableSpeed < 0) == stop_and_go


class TestHondaMinSteerSpeed:
  def test_alert(self):
    CP = CarInterface.get_params(CAR.HONDA_CITY_7G, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CAR.HONDA_CITY_7G]["pt"])

    for speed, alert in ((22, True), (46, False)):
      can = [packer.make_can_msg("WHEEL_SPEEDS", CanBus(CP).pt, {f"WHEEL_SPEED_{wheel}": speed for wheel in ("FL", "FR", "RL", "RR")})]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

      assert ("belowSteerSpeed" in [event.name for event in CS.events]) == alert, speed


class TestHondaMph:
  # The number each car sends for the speed it shows
  @parameterized.expand([(CAR.HONDA_CIVIC, 90, 144), (CAR.HONDA_CLARITY, 90, 144), (CAR.HONDA_PILOT, 90, 145)])
  def test_set_speed(self, candidate, mph, sent):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])
    parser = CANParser(DBC[candidate]["pt"], [("ACC_HUD", 0)], CanBus(CP).pt)

    can = [packer.make_can_msg("CAR_SPEED", CanBus(CP).pt, {"IMPERIAL_UNIT": 1}),
           packer.make_can_msg("CRUISE", CanBus(CP).pt, {"CRUISE_SPEED_PCM": sent})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    CC = car.CarControl.new_message()
    CC.hudControl.setSpeed = CS.cruiseState.speedCluster
    CC.hudControl.speedVisible = True
    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert round(CS.cruiseState.speedCluster * CV.MS_TO_MPH) == mph
    assert parser.vl["ACC_HUD"]["CRUISE_SPEED"] == sent


class TestHondaNidecHybrid:
  def update(self, flags, bus, message, values):
    CP = CarInterface.get_non_essential_params(CAR.HONDA_ODYSSEY_TWN)
    CP.flags |= int(flags)
    CI = CarInterface(CP, CarController, CarState)
    can = [CANPacker(DBC[CP.carFingerprint]["pt"]).make_can_msg(message, bus, values)]

    return CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

  @parameterized.expand([
    (CAR.ACURA_RLX, 0, 0, 100),
    (CAR.HONDA_ODYSSEY_TWN, 0, 100, 0),
    (CAR.HONDA_ODYSSEY_TWN, HondaFlags.HYBRID, 100, 0),
    (CAR.HONDA_ODYSSEY_TWN, HondaFlags.NIDEC_HYBRID, 0, 100),
  ])
  def test_brake_command(self, candidate, flags, brake, brake_hybrid):
    CP = CarInterface.get_non_essential_params(candidate)
    CP.flags |= int(flags)
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("BRAKE_COMMAND", 0)], 0)

    command = create_brake_command(CANPacker(DBC[CP.carFingerprint]["pt"]), CanBus(CP), 100, True, True, False, 0, CP, {"CHIME": 0})
    parser.update_strings([can_list_to_can_capnp([command])])

    values = parser.vl["BRAKE_COMMAND"]
    assert (values["COMPUTER_BRAKE"], values["COMPUTER_BRAKE_HYBRID"]) == (brake, brake_hybrid)
    assert (values["BRAKE_PUMP_REQUEST"], values["BRAKE_PUMP_REQUEST_HYBRID"]) == (brake > 0, brake_hybrid > 0)

  @parameterized.expand([
    (HondaFlags.NIDEC_HYBRID, "VSA_STATUS"),
    (HondaFlags.NIDEC_HYBRID | HondaFlags.HYBRID_ALT_BRAKEHOLD, "BRAKE_HOLD_HYBRID_ALT"),
  ])
  def test_brake_hold(self, flags, hold_message):
    for message in ("BRAKE_HOLD_HYBRID_ALT", "VSA_STATUS"):
      CS = self.update(flags, 0, message, {"BRAKE_HOLD_ACTIVE": 1})

      assert CS.brakeHoldActive == (message == hold_message), message

  # Cars that steer today can send 0x184 too, and their brakes stay as they are
  def test_detected_hybrid(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = {0x184: 8}

    CP = CarInterface.get_params(CAR.HONDA_CIVIC, fingerprint, [], docs=False, experimental_long=False)

    assert not CP.flags & HondaFlags.NIDEC_HYBRID

  @parameterized.expand([
    (CAR.ACURA_RLX, (), True, False),
    (CAR.ACURA_RLX, (0x223,), True, True),
    (CAR.HONDA_ODYSSEY_TWN, (), False, False),
    (CAR.HONDA_ODYSSEY_TWN, (0x223,), False, False),
    (CAR.HONDA_ODYSSEY_TWN, (0x184,), True, False),
    (CAR.HONDA_ODYSSEY_TWN, (0x184, 0x223), True, True),

    # FrogPilot variables
    (CAR.HONDA_CLARITY, (0x223,), True, True),
  ])
  def test_nidec_hybrid(self, candidate, messages, hybrid_brake, alt_brakehold):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = dict.fromkeys(messages, 8)

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=False)

    assert bool(CP.flags & HondaFlags.HYBRID_ALT_BRAKEHOLD) == alt_brakehold
    assert bool(CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HONDA_NIDEC_HYBRID) == hybrid_brake

  @parameterized.expand([(0, "COMPUTER_BRAKE"), (HondaFlags.HYBRID, "COMPUTER_BRAKE"), (HondaFlags.NIDEC_HYBRID, "COMPUTER_BRAKE_HYBRID")])
  def test_stock_aeb(self, flags, brake_signal):
    for signal in ("COMPUTER_BRAKE", "COMPUTER_BRAKE_HYBRID"):
      CS = self.update(flags, 2, "BRAKE_COMMAND", {"AEB_REQ_1": 1, signal: 100})

      assert CS.stockAeb == (signal == brake_signal), signal


class TestHondaOdysseyRC5:
  def get_interface(self, message):
    CP = CarInterface.get_params(CAR.HONDA_ODYSSEY_RC5, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([message])])

    return CI, CS

  @parameterized.expand([("cancel", CruiseButtons.CANCEL), ("resume", CruiseButtons.RES_ACCEL)])
  def test_button_press_copies_message(self, control, button):
    data = bytes.fromhex("1fffffffffffffc7")
    CI, CS = self.get_interface([0x1A6, 0, data, 0])
    assert CS.cruiseState.available

    CC = car.CarControl.new_message(cruiseControl={control: True})
    _, sends = CI.apply(CC.as_reader(), 0)
    ((sent, bus),) = ((data, bus) for address, _, data, bus in sends if address == 0x1A6)

    assert bus == 2
    assert sent[0] == button << 5 | 0x1f
    assert sent[1:7] == data[1:7]
    assert sent[7] & 0xc0 == 0xc0

    _, CS = self.get_interface([0x1A6, 0, sent, 0])  # refused with a wrong checksum
    assert CS.cruiseState.available

  def test_parking_brake(self):
    packer = CANPacker(DBC[CAR.HONDA_ODYSSEY_RC5]["pt"])

    for message, values, parking_brake in (("SCM_BUTTONS", {"PARKING_BRAKE_ON": 1}, False), ("EPB_STATUS", {"EPB_STATE": 3}, True)):
      _, CS = self.get_interface(packer.make_can_msg(message, 0, values))

      assert CS.parkingBrake == parking_brake, message


class TestHondaOwnCruise:
  @parameterized.expand([(CAR.ACURA_INTEGRA,), (CAR.HONDA_NVAN,), (CAR.HONDA_ODYSSEY_RC5,)])
  def test_experimental_long(self, candidate):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=True)

    assert not CP.openpilotLongitudinalControl


class TestHondaRadarInterface:
  def test_nidec_radar_state(self):
    CP = CarInterface.get_non_essential_params(CAR.HONDA_ODYSSEY)
    RI = RadarInterface(CP)
    packer = CANPacker(DBC[CP.carFingerprint]["radar"])
    tracks = [packer.make_can_msg(address, 1, {"LONG_DIST": 255.5}) for address in (*range(0x430, 0x43A), *range(0x440, 0x446))]

    for radar_state, errors in (
      (0x79, []),
      (0x68, ["radarUnavailableTemporary"]),
      (0x6E, ["radarUnavailableTemporary"]),
      (0x79, []),
      (0x69, ["fault", "wrongConfig"]),
      (0x00, ["fault"]),
      (0x79, []),
    ):
      state = packer.make_can_msg("RADAR_DIAGNOSTIC", 1, {"RADAR_STATE": radar_state})
      radar_data = RI.update([can_list_to_can_capnp([state, *tracks])])

      assert [str(error) for error in radar_data.errors] == errors, hex(radar_state)


class TestHondaRadarlessBraking:
  @parameterized.expand([(candidate, *addresses) for candidate in sorted(HONDA_BOSCH_RADARLESS)
                         if candidate.removesuffix("_MODIFIED") not in (CAR.ACURA_INTEGRA, CAR.HONDA_ODYSSEY_RC5)
                         for addresses in (({}, False), ({0x184: 8}, True), ({0x1BE: 3}, False))])
  def test_brake_assist(self, candidate, addresses, hybrid):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = addresses

    CP = CarInterface.get_params(candidate, fingerprint, [], docs=False, experimental_long=True)
    stock_car = candidate.removesuffix("_MODIFIED")
    while_braking = stock_car == CAR.ACURA_ADX or (stock_car == CAR.HONDA_CIVIC_2022 and hybrid)

    for accel, state, stopping_counter, brake_assist in ((-2., "pid", 0, while_braking), (-2., "stopping", 0, while_braking),
                                                         (-2., "stopping", 199, while_braking), (-2., "stopping", 200, True), (1., "pid", 0, False)):
      CI = CarInterface(CP, CarController, CarState)
      CI.update(car.CarControl.new_message(), [])
      CI.CC.stopping_counter = stopping_counter
      parser = CANParser(DBC[candidate]["pt"], [("ACC_CONTROL", 0)], CanBus(CP).pt)

      CC = car.CarControl.new_message(enabled=True, longActive=True)
      CC.actuators.accel = accel
      CC.actuators.longControlState = state
      _, sends = CI.apply(CC.as_reader(), 0)
      parser.update_strings([can_list_to_can_capnp(sends)])

      assert parser.vl["ACC_CONTROL"]["COMPUTER_BRAKE_ASSIST"] == brake_assist, (accel, state, stopping_counter)


class TestHondaRdx:
  def test_model_year(self, mocker):
    fingerprint = mocker.patch("openpilot.selfdrive.car.car_helpers.fingerprint")

    # 2024 to 2026, a VIN that couldn't be read, then another 2025
    for candidate, year_code, records in (
      (CAR.ACURA_RDX_3G_MMR, "R", False),
      (CAR.ACURA_RDX_3G_MMR, "S", True),
      (CAR.ACURA_RDX_3G_MMR, "T", False),
      (CAR.ACURA_RDX_3G_MMR, "0", False),
      (CAR.HONDA_CRV_6G, "S", False),
    ):
      vin = VIN_UNKNOWN[:9] + year_code + VIN_UNKNOWN[10:]
      fingerprint.return_value = (candidate, gen_empty_fingerprint(), vin, [], car.CarParams.FingerprintSource.fw, True)

      for release in (False, True):
        Params().put_bool("IsReleaseBranch", release)
        _, CP = get_car(None, None, False)

        assert CP.dashcamOnly == (records and release), (candidate, year_code, release)


class TestHondaRelease:
  @parameterized.expand([(CAR.ACURA_INTEGRA,), (CAR.ACURA_RLX,), (CAR.HONDA_CITY_7G_MMR,), (CAR.HONDA_CRV_SA,), (CAR.HONDA_FIT_4G,), (CAR.HONDA_NVAN,),
                         (CAR.HONDA_ODYSSEY_RC5,)])
  def test_records(self, candidate):
    for release in (False, True):
      Params().put_bool("IsReleaseBranch", release)

      assert CarInterface.get_params(candidate, gen_empty_fingerprint(), [], False, False).dashcamOnly == release


class TestHondaScmCarState:
  # The camera and powertrain messages newer openpilot reads on these cars. Waiting for any other could keep openpilot from turning on
  @parameterized.expand([
    (CAR.HONDA_CRV_6G, (), ("ACC_CONTROL", "ACC_HUD", "CAR_SPEED")),
    (CAR.HONDA_ODYSSEY_TWN, ("ACC_HUD", "BRAKE_COMMAND", "LKAS_HUD"), ("CRUISE", "STANDSTILL")),
  ])
  def test_can_valid(self, candidate, camera_messages, powertrain_messages):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])

    common_messages = ("ENGINE_DATA", "GEARBOX_AUTO", "POWERTRAIN_DATA", "SCM_BUTTONS", "SCM_FEEDBACK", "SEATBELT_STATUS", "STEER_STATUS", "STEERING_SENSORS",
                       "VSA_STATUS", "WHEEL_SPEEDS")
    can = [packer.make_can_msg(message, CanBus(CP).camera, {}) for message in camera_messages]
    can += [packer.make_can_msg(message, CanBus(CP).pt, {}) for message in common_messages + powertrain_messages]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.canValid

  @parameterized.expand([(CAR.HONDA_CRV_6G, "SCM_FEEDBACK"), (CAR.HONDA_ODYSSEY_TWN, "SCM_BUTTONS")])
  def test_door_and_parking_brake(self, candidate, scm_message):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[candidate]["pt"])

    can = [packer.make_can_msg(scm_message, CanBus(CP).pt, {"DRIVERS_DOOR_OPEN": 1, "PARKING_BRAKE_ON": 1})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.doorOpen
    assert CS.parkingBrake

  # One car for each CAN file these cars use
  @parameterized.expand([(CAR.ACURA_ILX,), (CAR.ACURA_RDX,), (CAR.HONDA_CRV,), (CAR.HONDA_CRV_EU,), (CAR.HONDA_FIT,)])
  def test_nidec_parking_brake(self, candidate):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([[0x1A6, 0, bytes.fromhex("0400000000000021"), CanBus(CP).pt]])])

    assert CS.parkingBrake


class TestHondaTlx:
  def test_recorded_frames(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1] = {0x1A3: 8}

    CP = CarInterface.get_params(CAR.ACURA_TLX_2G, fingerprint, [], docs=False, experimental_long=False)
    CI = CarInterface(CP, CarController, CarState)

    frames = {0x14A: "fff3000107fff301", 0x1A3: "4404102004000025", 0x326: "0ac4001000750015"}
    can = [[address, 0, bytes.fromhex(data), CanBus(CP).pt] for address, data in frames.items()]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.gearShifter == "drive"
    assert not CS.parkingBrake
    assert CS.steeringAngleDeg == pytest.approx(1.3)


class TestHondaUntestedParts:
  def test_release(self, mocker):
    fingerprint = mocker.patch("openpilot.selfdrive.car.car_helpers.fingerprint")
    source = car.CarParams.FingerprintSource

    for candidate, parts, records in (
      (CAR.HONDA_CIVIC_BOSCH, {0x18DA30F1: b"39990-TBF-A610", 0x18DAB0F1: b"36802-TBA-A160", 0x18DAB5F1: b"36161-TBJ-A020"}, False),
      (CAR.HONDA_CIVIC_BOSCH, {0x18DA30F1: b"39990-TBF-A610", 0x18DAB0F1: b"36802-TBJ-A020", 0x18DAB5F1: b"36161-TBJ-A020"}, True),
      (CAR.HONDA_CIVIC_BOSCH, {0x18DA28F1: b"57114-TBF-L130", 0x18DA53F1: b"77959-TBF-A030"}, True),
      (CAR.HONDA_E_ADVANCE, {0x18DAB0F1: b"36802-TYF-J020", 0x18DAB5F1: b"36161-TYF-J020"}, True),
      # two known parts were always enough
      (CAR.HONDA_CIVIC_BOSCH, {0x18DA28F1: b"57114-TBF-L130", 0x18DAB0F1: b"36802-TBJ-A020", 0x18DAEFF1: b"38897-TBA-A110"}, False),
    ):
      car_fw = [car.CarParams.CarFw(address=address, brand="honda", fwVersion=part + b"\x00\x00") for address, part in parts.items()]
      assert match_fw_to_car(car_fw, "", log=False)[1] == {candidate}, parts

      for release, picked_by, held in ((False, source.fw, False), (True, source.fw, records), (True, source.fixed, False)):
        Params().put_bool("IsReleaseBranch", release)
        fingerprint.return_value = (candidate, gen_empty_fingerprint(), VIN_UNKNOWN, car_fw, picked_by, True)
        _, CP = get_car(None, None, False)

        assert CP.dashcamOnly == held, (parts, release, picked_by)
