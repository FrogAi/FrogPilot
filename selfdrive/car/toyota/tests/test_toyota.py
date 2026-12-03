import json
import os
import pytest

from hypothesis import given, settings, strategies as st
from panda import Panda
from parameterized import parameterized

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.fw_versions import build_fw_dict
from openpilot.selfdrive.car.secoc import add_mac
from openpilot.selfdrive.car.toyota.carcontroller import CarController
from openpilot.selfdrive.car.toyota.carstate import CarState
from openpilot.selfdrive.car.toyota.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.toyota.interface import CarInterface
from openpilot.selfdrive.car.toyota.values import CAR, DBC, EPS_SCALE, TSS2_CAR, ANGLE_CONTROL_CAR, RADAR_ACC_CAR, SECOC_CAR, FW_QUERY_CONFIG, \
                                                  PLATFORM_CODE_ECUS, FUZZY_EXCLUDED_PLATFORMS, ToyotaFlags, get_platform_codes
from openpilot.selfdrive.controls.lib.longcontrol import LongControl
from openpilot.selfdrive.pandad import can_list_to_can_capnp

Ecu = car.CarParams.Ecu
ECU_NAME = {v: k for k, v in Ecu.schema.enumerants.items()}

ACC_CONTROL_ADDRESS = 0x343
PCM_CRUISE_ADDRESS = 0x1D2
SMART_DSU_ADDRESS = 0x2FF

LONG_FRAME = {"a_ego": 0., "accel": 0.5, "cancel": False, "cruise_standstill": False, "gvc": 0., "long_active": True, "pcm_acc_status": 8, "pitch": 0.,
              "standstill": False, "state": "pid", "v_ego": 10.}

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "stock_long_tune.json")) as f:
  STOCK_LONG_TUNE = json.load(f)

SECOC_KEY = bytes(range(16))  # made up


def check_fw_version(fw_version: bytes) -> bool:
  return b'?' not in fw_version


def decode_message(candidate, name, message):
  parser = CANParser(DBC[candidate]["pt"], [(name, 0)], 0)
  parser.update_strings([can_list_to_can_capnp([message])])

  return parser.vl[name]


def expand_script(script):
  frames = []
  for segment in script:
    for index in range(segment["frames"]):
      t = index / (segment["frames"] - 1)

      frame = {}
      for name, value in segment.items():
        if isinstance(value, list):
          frame[name] = value[0] + (value[1] - value[0]) * t
        else:
          frame[name] = value
      frames.append(frame)

  return frames


def run_frames(CP, frames):
  CI = CarInterface(CP, CarController, CarState)
  CI.update(car.CarControl.new_message(), [])

  sends = []
  for index, frame in enumerate(frames):
    CS = car.CarState.new_message()
    CS.aEgo = frame["a_ego"]
    CS.cruiseState.standstill = frame["cruise_standstill"]
    CS.standstill = frame["standstill"]
    CS.vEgo = frame["v_ego"]

    CI.CS.gvc = frame["gvc"]
    CI.CS.out = CS
    CI.CS.pcm_acc_status = frame["pcm_acc_status"]

    CC = car.CarControl.new_message()
    CC.actuators.accel = frame["accel"]
    CC.actuators.longControlState = frame["state"]
    CC.cruiseControl.cancel = frame["cancel"]
    CC.enabled = frame["long_active"]
    CC.longActive = frame["long_active"]
    CC.orientationNED = [0., frame["pitch"], 0.]

    _, frame_sends = CI.apply(CC.as_reader(), index * 10_000_000)
    sends.append(frame_sends)

  return sends


def toyota_params(candidate, smart_dsu=False):
  fingerprint = gen_empty_fingerprint()

  if smart_dsu:
    fingerprint[0][SMART_DSU_ADDRESS] = 8

  return CarInterface.get_params(candidate, fingerprint, [], False, False)


def update_wheel_speeds(CI, wheel_speeds, fault_bytes=()):
  values = {f"WHEEL_SPEED_{wheel}": wheel_speeds.get(wheel, 0.) for wheel in ("FL", "FR", "RL", "RR")}
  address, t, dat, bus = CANPacker(DBC[CI.CP.carFingerprint]["pt"]).make_can_msg("WHEEL_SPEEDS", 0, values)

  dat = bytearray(dat)
  for byte in fault_bytes:
    dat[byte] |= 0x80

  CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([(address, t, bytes(dat), bus)])])

  return CS, [event.name for event in CS.events]


class TestToyotaInterfaces:
  def test_car_sets(self):
    assert len(ANGLE_CONTROL_CAR - TSS2_CAR) == 0
    assert len(RADAR_ACC_CAR - TSS2_CAR) == 0

  def test_ls_without_dsu_reply(self):
    # a DSU that missed the firmware request still sends its own commands
    CP = CarInterface.get_params(CAR.LEXUS_LS, gen_empty_fingerprint(), [car.CarParams.CarFw(ecu=Ecu.engine)], False, False)

    assert not CP.openpilotLongitudinalControl
    assert CP.minEnableSpeed == -1.

  def test_lta_platforms(self):
    # At this time, only RAV4 2023 is expected to use LTA/angle control
    assert ANGLE_CONTROL_CAR == {CAR.TOYOTA_RAV4_TSS2_2023}

  def test_tss2_dbc(self):
    # We make some assumptions about TSS2 platforms,
    # like looking up certain signals only in this DBC
    for car_model, dbc in DBC.items():
      if car_model in TSS2_CAR and car_model not in SECOC_CAR:
        assert dbc["pt"] == "toyota_nodsu_pt_generated"

  def test_essential_ecus(self, subtests):
    # Asserts standard ECUs exist for each platform
    common_ecus = {Ecu.fwdRadar, Ecu.fwdCamera}
    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        present_ecus = {ecu[0] for ecu in ecus}
        missing_ecus = common_ecus - present_ecus
        assert len(missing_ecus) == 0

        # Some exceptions for other common ECUs
        if car_model not in (CAR.TOYOTA_ALPHARD_TSS2,):
          assert Ecu.abs in present_ecus

        if car_model not in (CAR.TOYOTA_MIRAI,):
          assert Ecu.engine in present_ecus

        if car_model not in (CAR.TOYOTA_PRIUS_V, CAR.LEXUS_CTH):
          assert Ecu.eps in present_ecus


class TestToyotaResumePrompt:
  @pytest.mark.parametrize("hybrid", [False, True])
  def test_standstill(self, hybrid):
    CP = CarInterface.get_params(CAR.TOYOTA_COROLLA_TSS2, gen_empty_fingerprint(), [], experimental_long=False, docs=False)
    if hybrid:
      CP.flags |= ToyotaFlags.HYBRID.value

    CI = CarInterface(CP, CarController, CarState)
    message = CANPacker(DBC[CP.carFingerprint]["pt"]).make_can_msg("PCM_CRUISE", 0, {"CRUISE_STATE": 7})
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([message])])

    assert ("resumeRequired" in [str(event.name) for event in CS.events]) == hybrid


class TestToyotaFingerprint:
  def test_non_essential_ecus(self, subtests):
    # Ensures only the cars that have multiple engine ECUs are in the engine non-essential ECU list
    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        engine_ecus = {ecu for ecu in ecus if ecu[0] == Ecu.engine}
        assert (len(engine_ecus) > 1) == (car_model in FW_QUERY_CONFIG.non_essential_ecus[Ecu.engine]), \
          f"Car model unexpectedly {'not ' if len(engine_ecus) > 1 else ''}in non-essential list"

  def test_valid_fw_versions(self, subtests):
    # Asserts all FW versions are valid
    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        for fws in ecus.values():
          for fw in fws:
            assert check_fw_version(fw), fw

  # Tests for part numbers, platform codes, and sub-versions which Toyota will use to fuzzy
  # fingerprint in the absence of full FW matches:
  @settings(max_examples=100)
  @given(data=st.data())
  def test_platform_codes_fuzzy_fw(self, data):
    fw_strategy = st.lists(st.binary())
    fws = data.draw(fw_strategy)
    get_platform_codes(fws)

  def test_platform_code_ecus_available(self, subtests):
    # Asserts ECU keys essential for fuzzy fingerprinting are available on all platforms
    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        for platform_code_ecu in PLATFORM_CODE_ECUS:
          if platform_code_ecu == Ecu.eps and car_model in (CAR.TOYOTA_PRIUS_V, CAR.LEXUS_CTH,):
            continue
          if platform_code_ecu == Ecu.abs and car_model in (CAR.TOYOTA_ALPHARD_TSS2,):
            continue
          assert platform_code_ecu in [e[0] for e in ecus]

  def test_fw_format(self, subtests):
    # Asserts:
    # - every supported ECU FW version returns one platform code
    # - every supported ECU FW version has a part number
    # - expected parsing of ECU sub-versions

    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        for ecu, fws in ecus.items():
          if ecu[0] not in PLATFORM_CODE_ECUS:
            continue

          codes = dict()
          for fw in fws:
            result = get_platform_codes([fw])
            # Check only one platform code and sub-version
            assert 1 == len(result), f"Unable to parse FW: {fw}"
            assert 1 == len(list(result.values())[0]), f"Unable to parse FW: {fw}"
            codes |= result

          # Toyota places the ECU part number in their FW versions, assert all parsable
          # Note that there is only one unique part number per ECU across the fleet, so this
          # is not important for identification, just a sanity check.
          assert all(code.count(b"-") > 1 for code in codes), f"FW does not have part number: {fw} {codes}"

  def test_platform_codes_spot_check(self):
    # Asserts basic platform code parsing behavior for a few cases
    results = get_platform_codes([
      b"F152607140\x00\x00\x00\x00\x00\x00",
      b"F152607171\x00\x00\x00\x00\x00\x00",
      b"F152607110\x00\x00\x00\x00\x00\x00",
      b"F152607180\x00\x00\x00\x00\x00\x00",
    ])
    assert results == {b"F1526-07-1": {b"10", b"40", b"71", b"80"}}

    results = get_platform_codes([
      b"\x028646F4104100\x00\x00\x00\x008646G5301200\x00\x00\x00\x00",
      b"\x028646F4104100\x00\x00\x00\x008646G3304000\x00\x00\x00\x00",
    ])
    assert results == {b"8646F-41-04": {b"100"}}

    # Short version has no part number
    results = get_platform_codes([
      b"\x0235870000\x00\x00\x00\x00\x00\x00\x00\x00A0202000\x00\x00\x00\x00\x00\x00\x00\x00",
      b"\x0235883000\x00\x00\x00\x00\x00\x00\x00\x00A0202000\x00\x00\x00\x00\x00\x00\x00\x00",
    ])
    assert results == {b"58-70": {b"000"}, b"58-83": {b"000"}}

    results = get_platform_codes([
      b"F152607110\x00\x00\x00\x00\x00\x00",
      b"F152607140\x00\x00\x00\x00\x00\x00",
      b"\x028646F4104100\x00\x00\x00\x008646G5301200\x00\x00\x00\x00",
      b"\x0235879000\x00\x00\x00\x00\x00\x00\x00\x00A4701000\x00\x00\x00\x00\x00\x00\x00\x00",
    ])
    assert results == {b"F1526-07-1": {b"10", b"40"}, b"8646F-41-04": {b"100"}, b"58-79": {b"000"}}

  def test_fuzzy_excluded_platforms(self):
    # Asserts a list of platforms that will not fuzzy fingerprint with platform codes due to them being shared.
    platforms_with_shared_codes = set()
    for platform, fw_by_addr in FW_VERSIONS.items():
      car_fw = []
      for ecu, fw_versions in fw_by_addr.items():
        ecu_name, addr, sub_addr = ecu
        for fw in fw_versions:
          car_fw.append({"ecu": ecu_name, "fwVersion": fw, "address": addr,
                         "subAddress": 0 if sub_addr is None else sub_addr})

      CP = car.CarParams.new_message(carFw=car_fw)
      matches = FW_QUERY_CONFIG.match_fw_to_car_fuzzy(build_fw_dict(CP.carFw), CP.carVin, FW_VERSIONS)
      if len(matches) == 1:
        assert list(matches)[0] == platform
      else:
        # If a platform has multiple matches, add it and its matches
        platforms_with_shared_codes |= {str(platform), *matches}

    assert platforms_with_shared_codes == FUZZY_EXCLUDED_PLATFORMS, (len(platforms_with_shared_codes), len(FW_VERSIONS))


class TestToyotaHud:
  @parameterized.expand([
    (CAR.LEXUS_ES_TSS2, False, False, "none", 0),
    (CAR.LEXUS_ES_TSS2, True, False, "none", 1),
    (CAR.LEXUS_ES_TSS2, True, True, "none", 2),
    (CAR.LEXUS_ES_TSS2, True, True, "ldw", 3),
    (CAR.TOYOTA_COROLLA, False, False, "none", 1),
  ])
  def test_steering_icon(self, platform, available, lat_active, visual_alert, lkas_status):
    CI = CarInterface(CarInterface.get_non_essential_params(platform), CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    CI.CS.out = car.CarState.new_message(cruiseState={"available": available})

    CC = car.CarControl.new_message(latActive=lat_active, hudControl={"visualAlert": visual_alert})
    hud = next(message for message in CI.apply(CC.as_reader(), 0)[1] if message[0] == 0x412)

    assert decode_message(platform, "LKAS_HUD", hud)["LKAS_STATUS"] == lkas_status


class TestToyotaLongitudinal:
  @parameterized.expand([(CAR.TOYOTA_RAV4, 1.5), (CAR.TOYOTA_RAV4_TSS2, 2.)])
  def test_accel_limit(self, platform, accel_max):
    assert CarInterface.get_pid_accel_limits(toyota_params(platform), 0., 0.) == (-3.5, accel_max)

  @parameterized.expand([
    (CAR.LEXUS_IS, False, [[], [PCM_CRUISE_ADDRESS], [PCM_CRUISE_ADDRESS], [PCM_CRUISE_ADDRESS]]),
    (CAR.LEXUS_IS, True, [[ACC_CONTROL_ADDRESS], [PCM_CRUISE_ADDRESS], [PCM_CRUISE_ADDRESS], [PCM_CRUISE_ADDRESS]]),
    (CAR.TOYOTA_RAV4, False, [[], [ACC_CONTROL_ADDRESS], [ACC_CONTROL_ADDRESS], [ACC_CONTROL_ADDRESS]]),
    (CAR.TOYOTA_RAV4, True, [[ACC_CONTROL_ADDRESS], [], [], [ACC_CONTROL_ADDRESS]]),
  ])
  def test_cancel(self, platform, openpilot_long, addresses):
    CP = toyota_params(platform, smart_dsu=openpilot_long)
    assert CP.openpilotLongitudinalControl == openpilot_long

    cruise_sends = []
    for sends in run_frames(CP, [{**LONG_FRAME, "cancel": frame > 0} for frame in range(4)]):
      cruise_sends.append([message for message in sends if message[0] in (ACC_CONTROL_ADDRESS, PCM_CRUISE_ADDRESS)])

    assert [[message[0] for message in sends] for sends in cruise_sends] == addresses
    if platform == CAR.TOYOTA_RAV4:
      assert decode_message(platform, "ACC_CONTROL", cruise_sends[3][0])["CANCEL_REQ"] == 1

  def test_gvc(self):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.LEXUS_ES_TSS2), CarController, CarState)

    CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([(0x320, 0, bytes.fromhex("000101c4e60000d7"), 0)])])

    assert CI.CS.gvc == pytest.approx(-1.04)

  def test_hybrid(self):
    CP = CarInterface.get_params(CAR.TOYOTA_RAV4_TSS2, gen_empty_fingerprint(), [car.CarParams.CarFw(ecu=Ecu.hybrid)], False, False)

    assert CP.flags & ToyotaFlags.HYBRID
    assert CP.longitudinalActuatorDelay == pytest.approx(0.15)

  @parameterized.expand([(True, 1.0, 0.0), (True, -0.5, -1.0), (False, 1.0, -1.0)])
  def test_leaving_from_a_stop(self, standstill, accel, starts_at):
    CP = CarInterface.get_params(CAR.LEXUS_ES_TSS2, gen_empty_fingerprint(), [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    CI.CS.out = car.CarState.new_message(standstill=standstill)

    for state, target, frames in (("stopping", -1.0, 100), ("pid", accel, 3)):
      CC = car.CarControl.new_message(enabled=True, longActive=True, actuators={"accel": target, "longControlState": state})
      for _ in range(frames):
        CI.apply(CC.as_reader(), 0)

    # it climbs at 4 m/s^3, in steps of 0.03 s
    assert CI.CC.prev_accel == pytest.approx(starts_at + 0.12)

  @parameterized.expand([(CAR.TOYOTA_RAV4,), (CAR.TOYOTA_RAV4_TSS2,)])
  def test_long_control(self, platform):
    long_control = LongControl(toyota_params(platform))

    assert long_control.update(True, car.CarState.new_message(vEgo=10.), 0.5, False, (-3.5, 2.)) == 0.5

  @parameterized.expand([(CAR.LEXUS_ES_TSS2, Ecu.engine), (CAR.TOYOTA_HIGHLANDER, Ecu.engine), (CAR.TOYOTA_PRIUS_TSS2, Ecu.hybrid),
                         (CAR.TOYOTA_RAV4, Ecu.engine)])
  def test_stock_controller(self, platform, ecu):
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [car.CarParams.CarFw(ecu=ecu)], False, False)
    assert CP.openpilotLongitudinalControl

    outputs = {"accel_cmd": [], "permit_braking": [], "release_standstill": []}
    for sends in run_frames(CP, expand_script(STOCK_LONG_TUNE["script"])):
      for message in sends:
        if message[0] == ACC_CONTROL_ADDRESS:
          values = decode_message(platform, "ACC_CONTROL", message)
          outputs["accel_cmd"].append(round(values["ACCEL_CMD"] * 1000))
          outputs["permit_braking"].append(values["PERMIT_BRAKING"])
          outputs["release_standstill"].append(values["RELEASE_STANDSTILL"])

    assert outputs == STOCK_LONG_TUNE["outputs"][platform]


class TestToyotaRav4Steering:
  @pytest.mark.parametrize("candidate", [CAR.TOYOTA_RAV4_TSS2, CAR.TOYOTA_RAV4_TSS2_2022])
  def test_release(self, candidate):
    Params().put_bool("IsReleaseBranch", True)

    assert toyota_params(candidate).lateralTuning.which() == "pid"


class TestToyotaSecOC:
  def test_accel(self):
    # the car already does what's asked, and it has no GVC to say so
    frame = {**LONG_FRAME, "a_ego": LONG_FRAME["accel"], "v_ego": 0.5}
    sends = {message[0]: message for message in run_frames(toyota_params(CAR.TOYOTA_RAV4_PRIME), [frame] * 100)[99]}

    assert decode_message(CAR.TOYOTA_RAV4_PRIME, "ACC_CONTROL", sends[ACC_CONTROL_ADDRESS])["ACCEL_CMD"] == 0.
    assert decode_message(CAR.TOYOTA_RAV4_PRIME, "ACC_CONTROL_2", sends[0x183])["ACCEL_CMD"] == pytest.approx(LONG_FRAME["accel"], abs=0.1)

  def test_gas_pressed(self):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_PRIME), CarController, CarState)
    packer = CANPacker(DBC[CI.CP.carFingerprint]["pt"])

    # ACC's own gas isn't the driver's
    for gas in (0., 0.005):
      message = packer.make_can_msg("GAS_PEDAL", 0, {"GAS_PEDAL_ACC": 0.5, "GAS_PEDAL_USER": gas})
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([message])])

      assert CS.gasPressed == (gas > 0.)

  def test_params(self):
    # a comma pedal, and a smartDSU for a radar and for a DSU, which these cars don't support
    fingerprint = gen_empty_fingerprint()
    fingerprint[0].update({0x201: 6, 0x2AA: 8, 0x2FF: 8})

    CP = CarInterface.get_params(CAR.TOYOTA_RAV4_PRIME, fingerprint, [], False, False)

    assert CP.secOcRequired
    assert CP.lateralTuning.which() == "torque"
    assert not CP.flags & (ToyotaFlags.DISABLE_RADAR | ToyotaFlags.RADAR_CAN_FILTER | ToyotaFlags.SMART_DSU)
    assert CP.safetyConfigs[0].safetyParam == EPS_SCALE[CAR.TOYOTA_RAV4_PRIME] | Panda.FLAG_TOYOTA_SECOC

  def test_signed_messages(self):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_PRIME), CarController, CarState)
    CI.CC.secoc_key = SECOC_KEY
    packer = CANPacker(DBC[CI.CP.carFingerprint]["pt"])

    # each message counts on its own, and all of them start over when the car's reset counter moves
    CC = car.CarControl.new_message()
    for reset_count in (5, 6):
      CI.update(CC, [can_list_to_can_capnp([packer.make_can_msg("SECOC_SYNCHRONIZATION", 0, {"RESET_CNT": reset_count, "TRIP_CNT": 300})])])

      message_counts = {0x131: 0, 0x183: 0, 0x2E4: 0}
      for _ in range(6):
        for message in CI.apply(CC.as_reader(), 0)[1]:
          if message[0] in message_counts:
            assert message == add_mac(SECOC_KEY, 300, reset_count, message_counts[message[0]], message)
            message_counts[message[0]] += 1

      assert message_counts == {0x131: 3, 0x183: 2, 0x2E4: 6}


class TestToyotaWheelSpeeds:
  @parameterized.expand(sorted({DBC[platform]["pt"] for platform in CAR}))
  def test_fault(self, dbc):
    platform = min(platform for platform in CAR if DBC[platform]["pt"] == dbc)
    CI = CarInterface(CarInterface.get_non_essential_params(platform), CarController, CarState)

    for fault_bytes in ((0,), (2,), (4,), (6,), ()):
      CS, events = update_wheel_speeds(CI, {"FL": 100., "FR": 100., "RL": 100., "RR": 100.}, fault_bytes)

      assert ("vehicleSensorsInvalid" in events) == (len(fault_bytes) > 0)
      assert CS.vEgoRaw == pytest.approx(100. / 3.6, abs=1e-3)

  def test_fault_angle_control(self):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.TOYOTA_RAV4_TSS2_2023), CarController, CarState)

    _, events = update_wheel_speeds(CI, {})

    assert "vehicleSensorsInvalid" in events

  @parameterized.expand([({}, True), ({"RR": -0.01}, False)])
  def test_standstill(self, wheel_speeds, standstill):
    CI = CarInterface(CarInterface.get_non_essential_params(CAR.LEXUS_ES_TSS2), CarController, CarState)

    CS, _ = update_wheel_speeds(CI, wheel_speeds)

    assert CS.standstill == standstill
