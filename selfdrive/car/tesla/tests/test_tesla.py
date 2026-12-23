import pytest
import re

from cereal import car
from opendbc.can.packer import CANPacker
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car import car_helpers, gen_empty_fingerprint
from openpilot.selfdrive.car.fw_versions import match_fw_to_car
from openpilot.selfdrive.car.tesla.carcontroller import CarController
from openpilot.selfdrive.car.tesla.carstate import CarState
from openpilot.selfdrive.car.tesla.fingerprints import FW_VERSIONS
from openpilot.selfdrive.car.tesla.interface import CarInterface
from openpilot.selfdrive.car.tesla.radar_interface import BOSCH_RADAR_CAN_ADDR, RADAR_MSG_COUNT, RADAR_START_ADDR, RadarInterface
from openpilot.selfdrive.car.tesla.values import CANBUS, CAR, DBC
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda import Panda
from panda.tests.libpanda import libpanda_py

ButtonType = car.CarState.ButtonEvent.Type
Ecu = car.CarParams.Ecu
EventName = car.CarEvent.EventName

# Fields prefixed unknown_* we observe structurally but don't know the meaning of.
# Only `platform` has evidence-backed semantic meaning (matches car_model in FW_VERSIONS).
#
# unknown_prefix is everything before the comma; we don't split it because we don't know what its
# parts mean, but observed shape is: <family>_<package>_<triplet> (<build>), e.g.
#   TeMYG4 _ Main     _ 0.0.0 (78)     or     TeM3 _ SP_XP002p2 _ 0.0.0 (23)
#   family   package    triplet build           family  package    triplet build
#
# After the comma, the version string decomposes into:
#   platform             : E/Y = car model (Model 3 / Y). The only field with known meaning.
#   variant_code         : differentiator WITHIN a platform — hardware/trim/calibration bits packed
#                          into <digit?><letters?><3-digit series>, e.g. '4HP015', '4003', 'L014',
#                          'PR003'. We don't fully know what the parts mean individually, but the
#                          whole string identifies a specific variant within the car model.
#   software_major/minor : numeric components after the first '.' — conventional release numbers.
#                          minor is optional (e.g. 'E4S014.27' has no minor).
#
# Suspected (not confirmed): for M3/MY, `TeM3_*` outer + no-leading-digit variant_code == HW3, and
# `TeMYG4_*` outer + leading-'4' variant_code == HW4 (the 'G4' in TeMYG4 likely denotes Gen 4).
#
# Example full parse of 'TeMYG4_Main_0.0.0 (78),E4HP015.05.0':
#   unknown_prefix='TeMYG4_Main_0.0.0 (78)'
#   platform=E  variant_code=4HP015  software_major=05  software_minor=0
FW_RE = re.compile(
  rb'^(?P<unknown_prefix>.+),' +
  rb'(?P<platform>[EY])' +
  rb'(?P<variant_code>\d?[A-Z]*\d{3})' +
  rb'\.(?P<software_major>\d+)' +
  rb'(?:\.(?P<software_minor>\d+))?$'
)

# HW1 answers with its part number
HW1_FW_RE = re.compile(rb'^\d{7}-\d{2}-[0-9A-Z]{3}\x00{10}$')

PLATFORM_TO_CAR = {
  b'E': CAR.TESLA_MODEL_3,
  b'Y': CAR.TESLA_MODEL_Y,
}


class TestTeslaFingerprint:
  def test_fw_platform_code(self):
    # Every EPS FW must parse and its platform letter must match the car it's filed under.
    for car_model, ecus in FW_VERSIONS.items():
      for fw in ecus.get((Ecu.eps, 0x730, None), []):
        if car_model == CAR.TESLA_MODEL_S_HW1:
          assert HW1_FW_RE.match(fw) is not None, f"Unparsable FW: {fw}"
          continue

        m = FW_RE.match(fw)

        assert m is not None, f"Unparsable FW: {fw}"
        assert PLATFORM_TO_CAR[m['platform']] == car_model, f"Platform letter {m['platform']!r} != {car_model}: {fw}"

  @pytest.mark.parametrize("fw, expected", [
    (b"TeMYG4_Legacy3Y_0.0.0 (5),E4015.99.9", {CAR.TESLA_MODEL_3}),
    (b"TeMYG4_Legacy3Y_0.0.0 (5),Y4003.99.9", {CAR.TESLA_MODEL_Y}),
    (b"TeMYG4_Legacy3Y_0.0.0 (999),Y4003.03.2", set()),  # a new build
    (b"TeMYG4_Legacy3Y_0.0.0 (5),S4003.03.2", set()),  # another model
    (b"TeMYG4_Legacy3Y_0.0.0 (5),Y4003", set()),  # not in the format
    (b"1016704-00-ZZZ" + bytes(10), set()),  # HW1
  ])
  def test_unlisted_fw(self, fw, expected):
    _, matches = match_fw_to_car([car.CarParams.CarFw(ecu=Ecu.eps, address=0x730, brand="tesla", fwVersion=fw)], "")
    assert matches == expected

  def test_radar_detection(self):
    # Test radar availability detection for cars with radar DBC defined
    for radar in (True, False):
      fingerprint = gen_empty_fingerprint()
      if radar:
        fingerprint[1][RADAR_START_ADDR] = 8
      CP = CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False)
      assert CP.radarUnavailable != radar

  @pytest.mark.parametrize("bus, address", [(CANBUS.autopilot_party, 0x489), (CANBUS.party, 0x054)])
  def test_older_software(self, bus, address):
    fingerprint = gen_empty_fingerprint()

    assert CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False).dashcamOnly

    fingerprint[bus][address] = 8

    assert not CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False).dashcamOnly


class TestTeslaUpdate:
  LISTED_FW = b"TeMYG4_Legacy3Y_0.0.0 (5),Y4003.03.2"
  UPDATED_FW = b"TeMYG4_Legacy3Y_0.0.0 (5),Y4003.99.9"

  def get_car(self, mocker, fw, release):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CANBUS.autopilot_party][0x489] = 8
    car_fw = [{"ecu": Ecu.eps, "address": 0x730, "brand": "tesla", "fwVersion": fw}]
    params = Params()
    params.put("CarParamsCache", car.CarParams.new_message(carFw=car_fw, carVin="1" * 17).to_bytes())
    params.put_bool("IsReleaseBranch", release)

    mocker.patch.object(car_helpers, "can_fingerprint", return_value=(None, fingerprint))
    mocker.patch.object(car_helpers.messaging, "drain_sock_raw")

    return car_helpers.get_car(None, None, False)[1]

  def test_picked_by_hand(self, mocker, monkeypatch):
    monkeypatch.setenv("FINGERPRINT", CAR.TESLA_MODEL_Y)

    assert not self.get_car(mocker, self.UPDATED_FW, True).dashcamOnly

  @pytest.mark.parametrize("fw, release, held", [(LISTED_FW, True, False), (UPDATED_FW, False, False), (UPDATED_FW, True, True)])
  def test_release(self, mocker, fw, release, held):
    CP = self.get_car(mocker, fw, release)

    assert CP.carFingerprint == CAR.TESLA_MODEL_Y
    assert CP.dashcamOnly == held


class TestTeslaHW1:
  def get_params(self, fingerprint=None, experimental_long=False):
    return CarInterface.get_params(CAR.TESLA_MODEL_S_HW1, fingerprint or gen_empty_fingerprint(), [], experimental_long, False)

  def update(self, *frames, fingerprint=None):
    """Each frame is {message: {signal: value}}. Returns the car state after the last one"""
    CI = CarInterface(self.get_params(fingerprint), CarController, CarState)
    packer = CANPacker(DBC[CAR.TESLA_MODEL_S_HW1]["pt"])

    for messages in frames:
      can = [packer.make_can_msg(name, CANBUS.autopilot_party if name == "DAS_control" else CANBUS.party, values) for name, values in messages.items()]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])
    return CS

  @pytest.mark.parametrize("experimental_long", [False, True])
  def test_params(self, experimental_long):
    CP = self.get_params(experimental_long=experimental_long)

    assert CP.openpilotLongitudinalControl == experimental_long
    assert CP.safetyConfigs[0].safetyParam == Panda.FLAG_TESLA_HW1 | (Panda.FLAG_TESLA_LONG_CONTROL if experimental_long else 0)

  @pytest.mark.parametrize("camera, release, dashcam", [(True, False, False), (True, True, True), (False, False, True)])
  def test_dashcam(self, camera, release, dashcam):
    # a car without Autopilot can have the same EPS firmware, and only records
    fingerprint = gen_empty_fingerprint()
    if camera:
      fingerprint[CANBUS.autopilot_party][0x488] = 4
    Params().put_bool("IsReleaseBranch", release)

    assert self.get_params(fingerprint).dashcamOnly == dashcam

  def test_autopark(self):
    # openpilot can't turn on while the camera parks the car, and can once cruise is turned on afterwards
    def frame(acc_state, cruise_state):
      return {"DAS_control": {"DAS_accState": acc_state}, "DI_state": {"DI_cruiseState": cruise_state}}

    for acc_state in range(16):
      assert self.update(frame(acc_state, 1), frame(acc_state, 2)).cruiseState.enabled == (acc_state not in range(5, 12)), acc_state

    for acc_state in range(5, 12):
      parked = (frame(11, 1), frame(11, 2), frame(acc_state, 2))
      assert not self.update(*parked).cruiseState.enabled, acc_state
      assert self.update(*parked, frame(0, 1), frame(0, 2)).cruiseState.enabled, acc_state

  def test_doors(self):
    doors = ("BOOT_STATE", "DOOR_STATE_FL", "DOOR_STATE_FR", "DOOR_STATE_FrontTrunk", "DOOR_STATE_RL", "DOOR_STATE_RR")
    assert not self.update({"GTW_carState": dict.fromkeys(doors, 0)}).doorOpen
    for door in doors:
      assert self.update({"GTW_carState": {door: 1}}).doorOpen, door

  @pytest.mark.parametrize("autosteer", [0, 1])
  def test_autosteer(self, autosteer):
    CS = self.update({"MCU_chassisControl": {"MCU_latControlEnable": autosteer}})

    assert (EventName.invalidAutosteerSetting in [event.name for event in CS.events]) == bool(autosteer)

  def test_reverse(self):
    CS = self.update({"DI_torque2": {"DI_vehicleSpeed": -5.0, "DI_gear": 2}})

    assert CS.vEgoRaw == pytest.approx(5.0 * CV.MPH_TO_MS, abs=1e-3)
    assert CS.gearShifter == car.CarState.GearShifter.reverse
    assert not CS.standstill

  @pytest.mark.parametrize("buckled", [0, 1])
  def test_seatbelt(self, buckled):
    sdm1 = gen_empty_fingerprint()
    sdm1[CANBUS.party][0x201] = 5

    assert self.update({"RCM_status": {"RCM_buckleDriverStatus": buckled}}).seatbeltUnlatched == (not buckled)
    assert self.update({"SDM1": {"SDM_bcklDrivStatus": buckled}}, fingerprint=sdm1).seatbeltUnlatched == (not buckled)

  def test_radar(self):
    assert self.get_params().radarUnavailable

    fingerprint = gen_empty_fingerprint()
    fingerprint[1][BOSCH_RADAR_CAN_ADDR] = 8
    CP = self.get_params(fingerprint)
    RI, packer = RadarInterface(CP), CANPacker(DBC[CP.carFingerprint]["radar"])

    def update(points, hw_fail=0):
      """points is {index: (dRel, yRel, vRel, the B message's cycle)}, the A messages are all from cycle 0"""
      messages = [packer.make_can_msg("TeslaRadarSguInfo", 1, {"RADC_HWFail": hw_fail})]
      for i in range(32):
        d_rel, y_rel, v_rel, cycle = points.get(i, (0, 0, 0, 0))
        messages.append(packer.make_can_msg(f"RadarPoint{i}_A", 1, {"Tracked": i in points, "LongDist": d_rel, "LatDist": y_rel, "LongSpeed": v_rel}))
        messages.append(packer.make_can_msg(f"RadarPoint{i}_B", 1, {"Index2": cycle}))
      return RI.update([can_list_to_can_capnp(messages)])

    rd = update({3: (40.0, 1.5, -2.0, 0), 31: (80.0, -3.0, 1.0, 1)})
    assert not rd.errors
    assert [(p.dRel, p.yRel, p.vRel) for p in rd.points] == [(40.0, 1.5, -2.0)]  # 31's messages are from two cycles
    track_id = rd.points[0].trackId

    rd = update({3: (39.0, 1.5, -2.0, 0), 31: (80.0, -3.0, 1.0, 0)})
    assert [p.dRel for p in rd.points] == [39.0, 80.0]
    assert rd.points[0].trackId == track_id

    rd = update({}, hw_fail=1)
    assert not rd.points
    assert [str(e) for e in rd.errors] == ["fault"]


class TestTeslaSteering:
  def test_steers_after_override(self):
    CP = CarInterface.get_params(CAR.TESLA_MODEL_3, gen_empty_fingerprint(), [], False, False)
    CI = CarInterface(CP, CarController, CarState)
    CI.CS.out = car.CarState.new_message(steeringAngleDeg=10., vEgoRaw=20.)

    CC = car.CarControl.new_message(latActive=True)
    CI.CS.hands_on_level = 3
    angles = [CI.apply(CC.as_reader(), 0)[0].steeringAngleDeg for _ in range(4)]

    assert angles == [10.] * 4

    CI.CS.hands_on_level = 0
    angles = [CI.apply(CC.as_reader(), 0)[0].steeringAngleDeg for _ in range(3)]

    assert 0. < angles[2] < 10.

  @pytest.mark.parametrize("car_model, direction", [(CAR.TESLA_MODEL_S_HW1, 1), (CAR.TESLA_MODEL_Y, -1)])
  def test_panda_never_refuses_steering(self, car_model, direction):
    """Turns on with the wheel held past the lateral accel limit, then brings it back, and runs the controller against the panda's own code"""
    CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], False, False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[car_model]["pt"])
    safety = libpanda_py.libpanda
    safety.set_safety_hooks(CP.safetyConfigs[-1].safetyModel.raw, CP.safetyConfigs[-1].safetyParam)
    safety.init_tests()

    sent, refused, steering = 0, 0, 0
    for frame in range(400):
      engaged, held = frame >= 100, frame < 200
      # the limits are 28.7 and 28.8 at this speed
      angle = direction * max(35.0 - 0.3 * max(frame - 200, 0), 10.0)

      safety.set_timer(frame * 10_000)
      can = [packer.make_can_msg("DI_state", 0, {"DI_cruiseState": 2 if engaged else 1})]
      if car_model == CAR.TESLA_MODEL_S_HW1:
        can += [packer.make_can_msg("DI_torque2", 0, {"DI_vehicleSpeed": 17.0 * CV.MS_TO_MPH}),
                packer.make_can_msg("EPAS_sysStatus", 0, {"EPAS_internalSAS": -angle, "EPAS_handsOnLevel": 3 if held else 0})]
      else:
        can += [packer.make_can_msg("DI_speed", 0, {"DI_vehicleSpeed": 17.0 * CV.MS_TO_KPH}),
                packer.make_can_msg("EPAS3S_sysStatus", 0, {"EPAS3S_internalSAS": -angle, "EPAS3S_handsOnLevel": 3 if held else 0})]
      for addr, _, dat, bus in can:
        safety.safety_rx_hook(libpanda_py.make_CANPacket(addr, bus, dat))
      CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

      CC = car.CarControl.new_message(enabled=engaged, latActive=engaged, actuators={"steeringAngleDeg": 10.0 * direction})
      for addr, _, dat, bus in CI.apply(CC.as_reader(), 0)[1]:
        refused += not safety.safety_tx_hook(libpanda_py.make_CANPacket(addr, bus, dat))
        if addr == 0x488:
          sent += 1
          steering += dat[2] >> 5 != 0  # DAS_steeringControlType

    assert sent == 200
    assert refused == 0
    assert steering > 80, "started too late"


class TestTeslaEvents:
  def get_events(self, message, bus, values, has_setting=True):
    fingerprint = gen_empty_fingerprint()
    if has_setting:
      fingerprint[CANBUS.autopilot_party][0x293] = 8
    CP = CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False)

    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    updates = [CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg(message, bus, values)])]) for _ in range(2)]
    return [[event.name for event in CS.events] for CS in updates]

  @pytest.mark.parametrize("has_setting, enabled, refused", [(True, 0, False), (True, 1, True), (False, 1, False)])
  def test_autosteer(self, has_setting, enabled, refused):
    first, second = self.get_events("DAS_settings", CANBUS.autopilot_party, {"DAS_autosteerEnabled": enabled}, has_setting)

    assert (EventName.invalidAutosteerSetting in first) == (EventName.invalidAutosteerSetting in second) == refused

  @pytest.mark.parametrize("values, disengages", [
    ({"EPAS3S_handsOnLevel": 2}, False),
    ({"EPAS3S_handsOnLevel": 3}, True),
    ({"EPAS3S_eacErrorCode": 9, "EPAS3S_eacStatus": 0}, True),
    ({"EPAS3S_eacErrorCode": 9, "EPAS3S_eacStatus": 1}, False),
  ])
  def test_steering_disengage(self, values, disengages):
    first, second = self.get_events("EPAS3S_sysStatus", CANBUS.party, values)

    assert (EventName.steerDisengage in first) == disengages
    assert EventName.steerDisengage not in second

  @pytest.mark.parametrize("control_type, active", [(1, False), (2, True)])
  def test_stock_lkas(self, control_type, active):
    first, second = self.get_events("DAS_steeringControl", CANBUS.autopilot_party, {"DAS_steeringControlType": control_type})

    assert (EventName.stockLkas in first) == (EventName.stockLkas in second) == active


class TestTeslaRadar:
  @pytest.mark.parametrize("signal, error", [
    ("sensorBlocked", "fault"),
    ("shortTermUnavailable", "radarUnavailableTemporary"),
    ("vehDynamicsError", "fault"),
  ])
  def test_errors(self, signal, error):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][RADAR_START_ADDR] = 8
    CP = CarInterface.get_params(CAR.TESLA_MODEL_3, fingerprint, [], False, False)
    packer = CANPacker(DBC[CP.carFingerprint]["radar"])

    messages = [packer.make_can_msg("RadarStatus", 1, {signal: 1})]
    for i in range(RADAR_MSG_COUNT // 2):
      messages += [packer.make_can_msg(f"RadarPoint{i}_A", 1, {}), packer.make_can_msg(f"RadarPoint{i}_B", 1, {})]

    radar = RadarInterface(CP).update([can_list_to_can_capnp(messages)])

    assert [str(e) for e in radar.errors] == [error]


class TestTeslaShownSpeed:
  @pytest.mark.parametrize("frames, shown", [
    (("d1d06b3d00000000",), 61 * CV.MPH_TO_MS),
    (("f9d06b6302000000",), 99 * CV.KPH_TO_MS),
    (("f9d06b6302000000", "96d16bff02000000"), 98 * CV.KPH_TO_MS),  # shows 99 km/h, then nothing
  ])
  def test_shown_speed(self, frames, shown):
    """The car measures 98 km/h in every frame. They're raw, since a packed one matches the DBC even where the DBC is wrong"""
    CP = CarInterface.get_params(CAR.TESLA_MODEL_Y, gen_empty_fingerprint(), [], False, False)
    CI = CarInterface(CP, CarController, CarState)

    for frame in frames:
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([[0x257, 0, bytes.fromhex(frame), CANBUS.party]])])

    assert CS.vEgoCluster == pytest.approx(shown, abs=1e-3)


class TestTeslaCancel:
  def cancels(self, *steps, experimental_long=True):
    """Each step is (frames, cruise on, scroll wheel pressed, stock cruise state). Returns the frames a cancel was pressed on."""
    CP = CarInterface.get_params(CAR.TESLA_MODEL_Y, gen_empty_fingerprint(), [], experimental_long, False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    pressed, frame = [], 0
    for frames, cruise, scroll, state in steps:
      for _ in range(frames):
        messages = [packer.make_can_msg("DI_state", CANBUS.party, {"DI_cruiseState": 2 if cruise else 1}),
                    packer.make_can_msg("UI_warning", CANBUS.party, {"scrollWheelPressed": scroll}),
                    packer.make_can_msg("DAS_control", CANBUS.autopilot_party, {"DAS_accState": state})]
        CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(messages)])
        pressed += [frame for event in CS.buttonEvents if event.type == ButtonType.cancel and event.pressed]
        frame += 1
    return pressed

  def test_press(self):
    assert self.cancels((100, False, 0, 4), (200, True, 0, 4), (10, True, 1, 4), (5, True, 0, 4), (50, True, 0, 13)) == [315]

  def test_not_a_press(self):
    assert not self.cancels((100, True, 0, 4), (50, True, 0, 13)), "no scroll wheel"
    assert not self.cancels((100, True, 0, 4), (10, True, 1, 4), (100, True, 0, 4), (50, True, 0, 13)), "scroll wheel over a second ago"
    assert not self.cancels((100, True, 0, 4), (10, True, 1, 4), (100, True, 0, 4)), "scroll wheel alone"
    assert not self.cancels((100, False, 0, 13), (10, True, 1, 13), (200, True, 0, 13)), "held since before it was on"
    assert not self.cancels((100, False, 0, 4), (10, True, 1, 4), (30, True, 0, 13), (10, True, 0, 4)), "while turning on"

  def test_stock_cruise(self):
    assert not self.cancels((200, True, 0, 4), (10, True, 1, 4), (50, True, 0, 13), experimental_long=False)
