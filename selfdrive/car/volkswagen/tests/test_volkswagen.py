import pytest
import random
import re

from cereal import car, log
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.volkswagen.carcontroller import CarController
from openpilot.selfdrive.car.volkswagen.carstate import CarState
from openpilot.selfdrive.car.volkswagen.interface import CarInterface
from openpilot.selfdrive.car.volkswagen.radar_interface import RadarInterface
from openpilot.selfdrive.car.volkswagen.values import CAR, DBC, FW_QUERY_CONFIG, WMI, VolkswagenFlags
from openpilot.selfdrive.car.volkswagen.fingerprints import FW_VERSIONS
from openpilot.selfdrive.controls.controlsd import Controls
from openpilot.selfdrive.monitoring.helpers import DriverMonitoring
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda import Panda
from panda.tests.libpanda import libpanda_py

Ecu = car.CarParams.Ecu
EventName = car.CarEvent.EventName
SafetyModel = car.CarParams.SafetyModel
State = log.ControlsState.OpenpilotState

CHASSIS_CODE_PATTERN = re.compile('[A-Z0-9]{2}')
# TODO: determine the unknown groups
SPARE_PART_FW_PATTERN = re.compile(b'\xf1\x87(?P<gateway>[0-9][0-9A-Z]{2})(?P<unknown>[0-9][0-9A-Z][0-9])(?P<unknown2>[0-9A-Z]{2}[0-9])([A-Z0-9]| )')


class TestVolkswagenCarState:
  def setup_car(self, candidate):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], experimental_long=False, docs=False)

    return CarInterface(CP, CarController, CarState), CANPacker(DBC[candidate]["pt"])

  def test_dash_speed(self):
    CI, packer = self.setup_car(CAR.VOLKSWAGEN_GOLF_MK7)

    can = [packer.make_can_msg("Kombi_01", 0, {"KBI_angez_Geschw": 104})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.vEgoCluster == pytest.approx(104 * CV.KPH_TO_MS, abs=0.01)

  def test_ev_gear(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][0x187] = 8

    CP = CarInterface.get_params(CAR.VOLKSWAGEN_GOLF_MK7, fingerprint, [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)

    # The bit next to the gear is a fault, and not part of it
    can = [CANPacker(DBC[CP.carFingerprint]["pt"]).make_can_msg("Motor_EV_01", 0, {"MO_Waehlpos": 5, "MO_Fehler_NTKreis": 1})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.gearShifter == "drive"

  def test_electric_parking_brake(self):
    CI, packer = self.setup_car(CAR.VOLKSWAGEN_GOLF_MK7)

    for light in (0, 1):
      for status, closed in enumerate((False, True, False, False)):  # open, closed, moving, fault
        can = [packer.make_can_msg("Kombi_01", 0, {"KBI_Handbremse": light}), packer.make_can_msg("EPB_01", 0, {"EPB_Status": status})]
        CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])
        assert CS.parkingBrake == (bool(light) or closed), (light, status)

  @pytest.mark.parametrize("candidate, message, signal", [
    (CAR.VOLKSWAGEN_GOLF_MK7, "GRA_ACC_01", "GRA_Verstellung_Zeitluecke"),
    (CAR.VOLKSWAGEN_PASSAT_NMS, "GRA_Neu", "GRA_Zeitluecke"),
  ])
  @pytest.mark.parametrize("value", [1, 2, 3])
  def test_distance_button(self, candidate, message, signal, value):
    CI, packer = self.setup_car(candidate)

    presses = []
    for state in (0, value, value, 0):
      can = [packer.make_can_msg(message, 0, {signal: state})]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])
      presses.append([(str(event.type), event.pressed) for event in CS.buttonEvents])

    assert presses == [[], [("gapAdjustCruise", True)], [], [("gapAdjustCruise", False)]]

  @pytest.mark.parametrize("status, temporary, permanent", [
    (0, False, True),  # disabled
    (1, True, False),  # initializing
    (4, True, False),  # rejected
  ])
  def test_steer_faults(self, status, temporary, permanent):
    CI, packer = self.setup_car(CAR.VOLKSWAGEN_GOLF_MK7)

    # The steering unit has had time to start
    for value in (3, status):
      can = [packer.make_can_msg("LH_EPS_03", 0, {"EPS_HCA_Status": value})]
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])
      for _ in range(602):
        CI.apply(car.CarControl.new_message().as_reader(), 0)

    assert CS.steerFaultTemporary == temporary
    assert CS.steerFaultPermanent == permanent

  def test_slow_steering_start(self):
    CI, packer = self.setup_car(CAR.VOLKSWAGEN_GOLF_MK7)

    # A fault only lasts once the steering unit has had openpilot's messages for 6 s, and they start at frame 1000
    faults = []
    for frame, status in enumerate([3] + [2] * 1700):
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg("LH_EPS_03", 0, {"EPS_HCA_Status": status})])])
      if frame >= 1000:
        CI.apply(car.CarControl.new_message().as_reader(), 0)

      faults.append((CS.steerFaultTemporary, CS.steerFaultPermanent))

    assert faults == [(False, False)] + [(True, False)] * 1601 + [(False, True)] * 99


class TestVolkswagenCollisionWarning:
  @pytest.mark.parametrize("candidate, gateway_message, hud_message, chime_bits", [
    (CAR.VOLKSWAGEN_GOLF_MK7, 0xFD, 0x30C, 0x3),
    (CAR.VOLKSWAGEN_PASSAT_NMS, 0x1A0, 0x56A, 0x1),
  ])
  def test_chime(self, candidate, gateway_message, hud_message, chime_bits):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][gateway_message] = 8
    CP = CarInterface.get_params(candidate, fingerprint, [], experimental_long=True, docs=False)

    for alert, chime in (("none", 0), ("steerRequired", 0), ("fcw", 1)):
      CI = CarInterface(CP, CarController, CarState)
      CI.update(car.CarControl.new_message(), [])
      CC = car.CarControl.new_message(hudControl={"visualAlert": alert})
      sent = {address: dat for address, _, dat, _ in CI.apply(CC.as_reader(), 0)[1]}

      assert sent[hud_message][4] >> 2 & chime_bits == chime, alert


class MebCar:
  def __init__(self, candidate, alt_gear=False, bsm=True, gateway=True, offset=0):
    fingerprint = gen_empty_fingerprint()
    fingerprint[offset][0x25D] = 8

    if alt_gear:
      fingerprint[offset][0x3DC] = 8

    if bsm:
      fingerprint[offset][0x24C] = 16

    if gateway:
      fingerprint[offset + 1][0x13D] = 32

    self.offset = offset

    self.camera = {
      "ACC_18": {},
      "AWV_03": {},
      "EA_01": {"EA_Funktionsstatus": 2},
      "MEB_Distance_01": {},
      "TA_01": {"Travel_Assist_Available": 1},
    }
    self.gateway = {
      "Airbag_02": {"AB_Gurtschloss_FA": 3},
      "ESC_50": {},
      "ESC_51": {f"{wheel}_Radgeschw": 72 for wheel in ("HL", "HR", "VL", "VR")},
      "ESP_21": {},
      "Gateway_72": {},
      "GRA_ACC_01": {},
      "KLR_01": {"KLR_Touchauswertung": 1},
      "LH_EPS_03": {},
      "LWI_01": {},
      "Motor_14": {},
      "Motor_51": {"TSK_Status": 2},
      "Motor_54": {"Engine_On": 1},
      "QFK_01": {"LatCon_HCA_Status": 2},
      "SMLS_01": {},
      "VMM_02": {},
      "ZV_02": {},
    }

    self.CP = CarInterface.get_params(candidate, fingerprint, [], experimental_long=False, docs=False)
    self.CI = CarInterface(self.CP, CarController, CarState)

    self.packer = CANPacker(DBC[candidate]["pt"])

    self.radar = RadarInterface(self.CP)

    if alt_gear:
      self.gateway["Gateway_73"] = {"GE_Fahrstufe": 8}
    else:
      self.gateway["Getriebe_11"] = {"GE_Fahrstufe": 8}

    if self.CP.flags & VolkswagenFlags.MEB_GEN2:
      self.gateway["MEB_Side_Assist_01"] = {}
    else:
      self.camera["MEB_Side_Assist_01"] = {}

  def get_can(self, skip=None, **signals):
    can = []
    for bus, messages in ((self.offset, self.gateway), (self.offset + 2, self.camera)):
      for name, values in messages.items():
        if name != skip:
          can.append(self.packer.make_can_msg(name, bus, values | signals.get(name, {})))

    return [can_list_to_can_capnp(can)]

  def send(self, CC):
    messages = {}
    for _ in range(6):
      for address, _, dat, bus in self.CI.apply(CC, 0)[1]:
        messages[address, bus] = dat

    return messages

  def step(self, skip=None, **signals):
    return self.CI.update(car.CarControl.new_message(), self.get_can(skip, **signals))


class TestVolkswagenMeb:
  def test_acc_faults(self):
    for excuse in ({"Motor_54": {"Engine_On": 0}}, {"VMM_02": {"Long_Control_Inhibit": 2}}):
      meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)
      for _ in range(20):
        assert not meb.step(Motor_51={"TSK_Status": 6}, **excuse).accFaulted

      faults = [meb.step(Motor_51={"TSK_Status": 6}).accFaulted for _ in range(20)]
      assert faults == [False] * 9 + [True] * 11

  def test_buttons(self):
    meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)
    cases = (
      ({"GRA_Abbrechen": 1}, "cancel", False),
      ({"GRA_Tip_Hoch": 1}, "accelCruise", False),
      ({"GRA_Tip_Runter": 1}, "decelCruise", False),
      ({"GRA_Tip_Wiederaufnahme": 1}, "resumeCruise", True),
      ({"GRA_Verstellung_Zeitluecke": 3}, "gapAdjustCruise", False),
    )

    for signals, button, engages in cases:
      for values, pressed in ((signals, True), ({}, False)):
        CS = meb.step(GRA_ACC_01=values)

        assert [(str(event.type), event.pressed) for event in CS.buttonEvents] == [(button, pressed)]
        assert (EventName.buttonEnable in [event.name.raw for event in CS.events]) == (engages and not pressed)

  def test_camera_harness(self):
    CP = MebCar(CAR.VOLKSWAGEN_ID4_MK1, gateway=False).CP

    assert CP.dashcamOnly and CP.radarUnavailable

  @pytest.mark.parametrize("candidate, alt_gear, offset", [
    (CAR.VOLKSWAGEN_ID4_MK1, False, 0),
    (CAR.VOLKSWAGEN_ID4_MK1, False, 4),
    (CAR.VOLKSWAGEN_ID4_MK1, True, 0),
    (CAR.VOLKSWAGEN_ID4_MK2, False, 0),
  ])
  def test_can_valid(self, candidate, alt_gear, offset):
    messages = MebCar(candidate, alt_gear=alt_gear, offset=offset)
    for skip in (None, *messages.camera, *messages.gateway):
      meb = MebCar(candidate, alt_gear=alt_gear, offset=offset)
      for _ in range(10):
        CS = meb.step(skip)

      assert CS.canValid == (skip in (None, "MEB_Distance_01", "ZV_02")), skip

  def test_car_not_ready(self):
    for signals, not_ready in (({}, False), ({"Motor_51": {"TSK_Status": 5}}, True), ({"VMM_02": {"Long_Control_Inhibit": 2}}, True)):
      CS = MebCar(CAR.VOLKSWAGEN_ID4_MK1).step(**signals)

      assert (EventName.carNotReady in [event.name.raw for event in CS.events]) == not_ready

  @pytest.mark.parametrize("candidate", [CAR.VOLKSWAGEN_ID4_MK1, CAR.VOLKSWAGEN_ID4_MK2])
  def test_car_state(self, candidate):
    stopped = {f"{wheel}_Radgeschw": 0 for wheel in ("HL", "HR", "VL", "VR")}

    cases = (
      ({"Airbag_02": {"AB_Gurtschloss_FA": 2}}, "seatbeltUnlatched", True),
      ({"AWV_03": {"AEB_Active": 1}}, "stockAeb", True),
      ({"AWV_03": {"AWV_Unavailable": 1}}, "accFaulted", True),
      ({"ESC_50": {"EPB_Status": 1}}, "parkingBrake", True),
      ({"ESC_50": {"EPB_Status": 4}}, "parkingBrake", True),
      ({"ESC_51": stopped}, "standstill", True),
      ({"ESP_21": {"ESP_Eingriff": 1}}, "espActive", True),
      ({"ESP_21": {"ESP_Tastung_passiv": 1}}, "espDisabled", True),
      ({"Gateway_72": {"ZV_02_alt": 1}, "ZV_02": {"ZV_FT_offen": 1}}, "doorOpen", True),
      ({"Gateway_72": {"ZV_HD_offen": 1}}, "doorOpen", True),
      ({"LWI_01": {"LWI_Lenkradwinkel": 30, "LWI_VZ_Lenkradwinkel": 1}}, "steeringAngleDeg", pytest.approx(-30., abs=0.1)),
      ({"MEB_Side_Assist_01": {"Blind_Spot_Info_Driver": 1}}, "leftBlindspot", True),
      ({"MEB_Side_Assist_01": {"Blind_Spot_Info_Passenger": 1}}, "rightBlindspot", True),
      ({"MEB_Side_Assist_01": {"Blind_Spot_Warn_Driver": 1}}, "leftBlindspot", True),
      ({"MEB_Side_Assist_01": {"Blind_Spot_Warn_Passenger": 1}}, "rightBlindspot", True),
      ({"Motor_14": {"MO_Fahrer_bremst": 1}}, "brakePressed", True),
      ({"Motor_51": {"Accel_Pedal_Pressure": 0.4}}, "gasPressed", True),
      ({"SMLS_01": {"BH_Blinker_li": 1}}, "leftBlinker", True),
      ({"SMLS_01": {"BH_Blinker_re": 1}}, "rightBlinker", True),
    )

    for signals, field, value in cases:
      meb = MebCar(candidate)

      assert getattr(meb.step(), field) != value, field
      assert getattr(meb.step(**signals), field) == value, field

    assert not MebCar(candidate).step(Gateway_72={"ZV_02_alt": 1, "ZV_FT_offen": 1}).doorOpen
    assert MebCar(candidate, alt_gear=True).step().gearShifter == "drive"

  def test_cluster(self):
    meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)
    meb.step()

    CC = car.CarControl.new_message(enabled=True, latActive=True, longActive=True)
    CC.hudControl = {"leadDistanceBars": 2, "setSpeed": 100 * CV.KPH_TO_MS, "visualAlert": "steerRequired"}

    messages = meb.send(CC.as_reader())
    acc_hud, lane_hud = messages[0x300, 0], messages[0x397, 0]
    assert ((acc_hud[10] & 0x3F) << 4 | acc_hud[9] >> 4) * 0.32 == pytest.approx(100, abs=0.32)
    assert acc_hud[12] >> 5 == 2
    assert acc_hud[26] & 0x7 == 3
    assert lane_hud[2] & 0xF == 8

    # The distance bars show for 4 s after a change
    shown = []
    for distance_bars in (3, 1):
      CC.hudControl.leadDistanceBars = distance_bars
      shown.extend(meb.send(CC.as_reader())[0x300, 0][14] >> 1 & 1 for _ in range(80))

    assert shown == ([1] * 67 + [0] * 13) * 2

  def test_curvature_command(self):
    meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)

    def get_curvature(curvature, current_curvature, lat_active=True, updates=100, **signals):
      CC = car.CarControl.new_message(latActive=lat_active, currentCurvature=current_curvature, actuators={"curvature": curvature})
      for _ in range(updates):
        meb.step(**signals)
        dat = meb.send(CC.as_reader())[0x303, 0]

      return ((dat[4] & 0x7F) << 8 | dat[3]) * 6.7e-6 * (-1, 1)[dat[4] >> 7]

    # The rack measures more curvature than openpilot does, so it's asked for that much more
    assert get_curvature(-0.002, -0.0005, QFK_01={"Curvature": 0.001}) == pytest.approx(-0.0025, abs=1e-5)

    assert get_curvature(1., 0.) == pytest.approx(3.5886 / 20**2, abs=1e-5)

    # While it lets go, the rack is asked for the curve it's already in
    assert get_curvature(1., 0., lat_active=False, updates=8, QFK_01={"Curvature": 0.007, "Curvature_VZ": 1}) == pytest.approx(0.007, abs=1e-5)

    # The rack faults past 0.195
    assert get_curvature(1., 0., ESC_51={f"{wheel}_Radgeschw": 0 for wheel in ("HL", "HR", "VL", "VR")}) == pytest.approx(0.195, abs=1e-5)

  @pytest.mark.parametrize("candidate, held", [
    (CAR.VOLKSWAGEN_ID4_MK1, {"ESC_50": {"Standstill": 1}}),
    (CAR.VOLKSWAGEN_ID4_MK2, {"VMM_02": {"HMS_Status": 1}}),
  ])
  def test_drive_off_and_hold(self, candidate, held):
    halten, anfahren, rampe = 1, 4, 5
    crawling = {"ESC_51": {f"{wheel}_Radgeschw": 3 for wheel in ("HL", "HR", "VL", "VR")}}

    meb = MebCar(candidate)

    def get_acc(enabled, state, **signals):
      meb.step(**signals)

      CC = car.CarControl.new_message(enabled=enabled, longActive=enabled)
      CC.actuators.accel = -1.
      CC.actuators.longControlState = state
      dat = meb.send(CC.as_reader())[0x14D, 0]

      accel = ((dat[4] & 0x7) << 8 | dat[3]) * 0.005 - 7.22
      return pytest.approx(accel, abs=0.01), dat[7] >> 4 & 0x7, dat[9] >> 5

    assert get_acc(False, "off") == (3.01, 2, 0)
    assert get_acc(True, "stopping") == (-1., 3, halten)
    assert get_acc(True, "stopping", **held) == (3.01, 3, halten)
    assert get_acc(True, "pid", **held) == (-1., 3, anfahren)

    # The hold ends before the car moves
    assert get_acc(True, "pid", ESC_50={"Standstill": 1})[2] == anfahren
    assert get_acc(True, "pid", **crawling)[2] == rampe
    assert get_acc(True, "pid")[2] == 0

    # Letting go of a hold always passes through the ramp
    get_acc(True, "stopping", **held)
    CC = car.CarControl.new_message()
    holds = [dat[9] >> 5 for _ in range(16) for address, _, dat, _ in meb.CI.apply(CC.as_reader(), 0)[1] if address == 0x14D]
    assert holds == [rampe] * 5 + [0] * 3

  def test_driver_monitoring(self):
    meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)
    meb.step()

    controls = Controls(CI=meb.CI)

    sent = {}
    controls.pm.send = lambda name, message: sent.update({name: message.as_reader()})

    distracted = log.DriverStateV2.new_message()
    distracted.leftDriverData = {
      "faceOrientation": [0., 0., 0.],
      "faceOrientationStd": [0., 0., 0.],
      "facePosition": [0., 0.],
      "facePositionStd": [0., 0.],
      "faceProb": 1.,
      "leftBlinkProb": 1.,
      "leftEyeProb": 1.,
      "notReadyProb": [0., 0.],
      "readyProb": [0., 0., 0., 0.],
      "rightBlinkProb": 1.,
      "rightEyeProb": 1.,
    }

    attentive = distracted.copy()
    attentive.leftDriverData.leftBlinkProb = 0.
    attentive.leftDriverData.rightBlinkProb = 0.

    monitoring = DriverMonitoring()

    def hands_on(driver, state):
      controls.active = controls.enabled = state != State.disabled
      controls.state = state

      monitoring._update_states(driver, [0., 0., 0.], 20., controls.enabled)
      monitoring._update_events(False, controls.enabled, False, False, 20.)
      controls.sm.update_msgs(0., [monitoring.get_state_packet().as_reader()])

      CS = meb.CI.CS.out
      CC, lac_log = controls.state_control(CS)
      controls.publish_logs(CS, 0., CC, lac_log)

      messages = meb.send(sent["carControl"].carControl)
      touch = [(messages[0x25D, bus][2:5], messages[0x25D, bus][5] & 0xF) for bus in (0, 2)]
      assert touch in ([(b"\x00\x00\x00", 1)] * 2, [(bytes([80, 200, 10]), 10)] * 2)

      return touch[0][1] == 10

    assert not hands_on(attentive, State.disabled)
    assert hands_on(attentive, State.enabled)
    assert not hands_on(attentive, State.softDisabling)
    assert hands_on(attentive, State.enabled)

    red_alert = []
    touching = []
    for _ in range(int(20. / monitoring.settings._DT_DMON)):
      touching.append(hands_on(distracted, State.enabled))
      red_alert.append(EventName.driverDistracted in monitoring.current_events.names)

    assert touching.index(False) - red_alert.index(True) in (0, 1)
    assert not any(touching[touching.index(False):])

    # Looking back at the road isn't enough once it's this late, openpilot has to be turned off first
    assert not hands_on(attentive, State.enabled)
    assert not hands_on(attentive, State.disabled)
    assert hands_on(attentive, State.enabled)

  @pytest.mark.parametrize("candidate, offset", [(CAR.VOLKSWAGEN_ID4_MK1, 0), (CAR.VOLKSWAGEN_ID4_MK1, 4), (CAR.VOLKSWAGEN_ID4_MK2, 0)])
  def test_params(self, candidate, offset):
    CP = MebCar(candidate, offset=offset).CP

    assert CP.openpilotLongitudinalControl and not CP.dashcamOnly
    assert CP.safetyConfigs[-1].safetyParam == 4 + 2 * (candidate == CAR.VOLKSWAGEN_ID4_MK2)
    assert [config.safetyModel.raw for config in CP.safetyConfigs] == [SafetyModel.noOutput] * (offset // 4) + [SafetyModel.volkswagenMeb]

  def test_radar(self):
    meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)
    lead = {"Same_Lane_01_Lat_Distance": 1.04, "Same_Lane_01_Long_Distance": 50, "Same_Lane_01_ObjectID": 7, "Same_Lane_01_Rel_Velo": -5}
    other = {"Left_Lane_02_Lat_Distance": 3.9, "Left_Lane_02_Long_Distance": 20, "Left_Lane_02_ObjectID": 9, "Left_Lane_02_Rel_Velo": 2}

    def get_radar(**signals):
      return meb.radar.update(meb.get_can(MEB_Distance_01=signals))

    for _ in range(10):
      radar = get_radar(**lead)

    assert not len(radar.errors)
    assert [(point.dRel, point.trackId, point.vRel, point.yRel) for point in radar.points] == [(50., 0, -5., pytest.approx(1.04))]

    assert [point.trackId for point in get_radar(**lead, **other).points] == [0, 1]
    assert [point.dRel for point in get_radar(**other).points] == [20.]

    assert [str(error) for error in get_radar(Distance_Status=3).errors] == ["radarUnavailableTemporary"]
    assert [str(error) for error in get_radar(**lead | {"Left_Lane_01_ObjectID": 7}).errors] == ["fault"]
    assert meb.radar.update(meb.get_can(skip="MEB_Distance_01")) is None

  @pytest.mark.parametrize("gear, status, temporary, permanent", [
    (5, 0, False, False),
    (5, 3, False, True),
    (5, 7, False, False),
    (8, 5, True, False),
    (8, 7, True, False),
  ])
  def test_steer_faults(self, gear, status, temporary, permanent):
    meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)
    meb.step()

    # The steering unit has had time to start
    for _ in range(101):
      meb.send(car.CarControl.new_message().as_reader())

    CS = meb.step(Getriebe_11={"GE_Fahrstufe": gear}, QFK_01={"LatCon_HCA_Status": status})

    assert CS.steerFaultTemporary == temporary
    assert CS.steerFaultPermanent == permanent

  @pytest.mark.parametrize("candidate", [CAR.VOLKSWAGEN_ID4_MK1, CAR.VOLKSWAGEN_ID4_MK2])
  def test_steering_never_refused(self, candidate):
    """Lets go of the steering in a curve that openpilot asks more of than the car turns, for a moment and for good, while the panda still allows it"""
    meb = MebCar(candidate)
    packer = CANPacker(DBC[candidate]["pt"])
    curvature = {"Curvature": 0.002, "Curvature_VZ": 1}
    released = (*range(200, 204), *range(300, 400))

    safety = libpanda_py.libpanda
    safety.set_safety_hooks(meb.CP.safetyConfigs[-1].safetyModel.raw, meb.CP.safetyConfigs[-1].safetyParam)
    safety.init_tests()

    refused = []
    for frame in range(400):
      safety.set_timer(int(frame * DT_CTRL * 1e6))
      for name, values in (("ESC_51", meb.gateway["ESC_51"]), ("ESP_21", {"ESP_v_Signal": 72}), ("QFK_01", curvature)):
        address, _, dat, bus = packer.make_can_msg(name, 0, values)
        assert safety.safety_rx_hook(libpanda_py.make_CANPacket(address, bus, dat))

      safety.set_controls_allowed(True)

      meb.step(QFK_01=curvature)
      CC = car.CarControl.new_message(latActive=frame not in released, currentCurvature=0.002, actuators={"curvature": 0.006})
      for address, _, dat, bus in meb.CI.apply(CC.as_reader(), 0)[1]:
        if address == 0x303:
          refused.append(not safety.safety_tx_hook(libpanda_py.make_CANPacket(address, bus, dat)))

    assert refused == [False] * 200

  def test_steering_power(self):
    meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)
    CC = car.CarControl.new_message(latActive=True)

    def get_power(**signals):
      meb.step(**signals)
      dat = meb.send(CC.as_reader())[0x303, 0]
      return dat[1] >> 4, dat[2] * 0.4

    ramp = [get_power() for _ in range(10)]
    assert [power for _, power in ramp] == pytest.approx([6., 12., 18., 24., 30., 36., 42., 48., 50., 50.])

    # The driver takes over
    ramp = [get_power(LH_EPS_03={"EPS_Lenkmoment": 300}) for _ in range(10)]
    assert [power for _, power in ramp] == pytest.approx([44., 38., 32., 26., 20., 14., 8., 4., 4., 4.])

    CC.latActive = False
    assert get_power() == (2, 0.)

  def test_steering_pressed(self):
    meb = MebCar(CAR.VOLKSWAGEN_ID4_MK1)

    for torque, pressed in ((99, False), (101, True)):
      for _ in range(10):
        CS = meb.step(LH_EPS_03={"EPS_Lenkmoment": torque, "EPS_VZ_Lenkmoment": 1})

      assert CS.steeringPressed == pressed
      assert CS.steeringTorque == -torque

  @pytest.mark.parametrize("candidate", [CAR.CUPRA_BORN_MK1, CAR.VOLKSWAGEN_ID4_MK1, CAR.VOLKSWAGEN_ID4_MK2])
  @pytest.mark.parametrize("release", [False, True])
  def test_travel_assist_button(self, candidate, release):
    Params().put_bool("IsReleaseBranch", release)

    meb = MebCar(candidate)
    meb.step()

    assert bool(meb.CP.safetyConfigs[0].safetyParam & Panda.FLAG_VOLKSWAGEN_MEB_TRAVEL_ASSIST_BUTTON) != release

    presses, enables = [], []
    for set_button, travel_assist in ((1, 0), (1, 1), (0, 1), (0, 0)):
      CS = meb.step(GRA_ACC_01={"GRA_Tip_Setzen": set_button, "GRA_TravelAssist": travel_assist})
      presses.append([event.pressed for event in CS.buttonEvents])
      enables.append(EventName.buttonEnable in [event.name.raw for event in CS.events])

    # one button with SET, and a release only has SET
    assert presses == ([[True], [], [False], []] if release else [[True], [], [], [False]])
    assert enables == [press == [False] for press in presses]


class TestVolkswagenGasOverride:
  @pytest.mark.parametrize("v_ego, hold, hold_request", [(0, 1, 4), (0, 0, 4), (20, 0, 0)])
  def test_gas_override(self, v_ego, hold, hold_request):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][0xFD] = 8  # gateway harness
    CP = CarInterface.get_params(CAR.VOLKSWAGEN_GOLF_MK7, fingerprint, [], experimental_long=True, docs=False)
    CI, packer = CarInterface(CP, CarController, CarState), CANPacker(DBC[CP.carFingerprint]["pt"])
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("ACC_02", 0), ("ACC_06", 0), ("ACC_07", 0)], 0)

    can = [
      packer.make_can_msg("ESP_19", 0, {f"ESP_{wheel}_Radgeschw_02": v_ego * CV.MS_TO_KPH for wheel in ("HL", "HR", "VL", "VR")}),
      packer.make_can_msg("ESP_21", 0, {"ESP_Haltebestaetigung": hold}),
    ]
    CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    # longControlState is a frame old, so it can still say stopping as the gas is pressed
    CC = car.CarControl.new_message(enabled=True, actuators={"longControlState": "stopping"}, cruiseControl={"override": True})
    parser.update_strings([can_list_to_can_capnp(CI.apply(CC.as_reader(), 0)[1], msgtype="sendcan")], sendcan=True)

    assert parser.vl["ACC_02"]["ACC_Status_Anzeige"] == 4
    assert parser.vl["ACC_06"]["ACC_StartStopp_Info"]  # the cruise stays on
    assert parser.vl["ACC_06"]["ACC_Status_ACC"] == 4
    assert parser.vl["ACC_07"]["ACC_Anforderung_HMS"] == hold_request
    for message in ("ACC_06", "ACC_07"):
      assert parser.vl[message]["ACC_Sollbeschleunigung_02"] == pytest.approx(3.01)
      assert parser.vl[message]["ACC_Anfahren"] == (hold_request == 4)
      assert not parser.vl[message]["ACC_Anhalten"]


class TestVolkswagenInterface:
  def test_experimental_long_unavailable(self):
    # An empty fingerprint is the camera harness
    CP = CarInterface.get_params(CAR.VOLKSWAGEN_GOLF_MK7, gen_empty_fingerprint(), [], experimental_long=True, docs=False)
    assert not CP.openpilotLongitudinalControl

  def test_radar_counters(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[1][0xFD] = 8  # gateway harness
    CP = CarInterface.get_params(CAR.VOLKSWAGEN_GOLF_MK7, fingerprint, [], experimental_long=True, docs=False)
    CI, packer = CarInterface(CP, CarController, CarState), CANPacker(DBC[CP.carFingerprint]["pt"])

    can = [packer.make_can_msg(message, 2, {"COUNTER": counter}) for message, counter in (("ACC_02", 3), ("ACC_06", 15), ("ACC_07", 9))]
    CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    counters = {0x30C: [], 0x122: [], 0x12E: []}
    for _ in range(7):
      for address, _, dat, _ in CI.apply(car.CarControl.new_message().as_reader(), 0)[1]:
        if address in counters:
          counters[address].append(dat[1] & 0xF)

    assert counters == {0x30C: [4, 5], 0x122: [0, 1, 2, 3], 0x12E: [10, 11, 12, 13]}


class TestVolkswagenMqbEvo:
  def get_params(self, candidate=CAR.VOLKSWAGEN_GOLF_MK8, gateway=True, offset=0):
    fingerprint = gen_empty_fingerprint()
    fingerprint[offset][0x24C] = 16  # MEB_Side_Assist_01
    if gateway:
      fingerprint[offset + 1][0xFD] = 8
    return CarInterface.get_params(candidate, fingerprint, [], experimental_long=True, docs=False)

  @pytest.mark.parametrize("candidate", [CAR.SKODA_OCTAVIA_MK4, CAR.VOLKSWAGEN_GOLF_MK8])
  @pytest.mark.parametrize("gateway", [True, False])
  @pytest.mark.parametrize("release", [True, False])
  def test_only_records(self, candidate, gateway, release):
    Params().put_bool("IsReleaseBranch", release)
    CP = self.get_params(candidate, gateway)

    assert CP.dashcamOnly and not CP.experimentalLongitudinalAvailable
    assert [config.safetyModel for config in CP.safetyConfigs] == [SafetyModel.noOutput]

  @pytest.mark.parametrize("offset", [0, 4])
  def test_readings(self, offset):
    CI = CarInterface(self.get_params(offset=offset), CarController, CarState)
    packer = CANPacker(DBC[CI.CP.carFingerprint]["pt"])

    def update(message, bus, values):
      return CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg(message, bus + offset, values)])])

    for set_speed, expected in ((100.16, 100.16), (327.04, 0)):  # the last is no set speed
      CS = update("ACC_19", 2, {"ACC_Wunschgeschw_02": set_speed})
      assert CS.cruiseState.speed * CV.MS_TO_KPH == pytest.approx(expected, abs=1e-3)

    for message, bus, signal in (("ACC_19", 2, "ACC_Limiter_Mode"), ("Motor_51", 0, "TSK_Limiter_ausgewaehlt")):
      for value in (True, False):
        assert update(message, bus, {signal: value}).cruiseState.nonAdaptive == value

    for status in range(8):
      CS = update("Motor_51", 0, {"TSK_Status": status})
      assert (CS.cruiseState.available, CS.cruiseState.enabled, CS.accFaulted) == (2 <= status <= 5, 3 <= status <= 5, status >= 6)

    for side in ("Driver", "Passenger"):
      CS = update("MEB_Side_Assist_01", 0, {f"Blind_Spot_Info_{side}": 1})
      assert (CS.leftBlindspot, CS.rightBlindspot) == (side == "Driver", side == "Passenger")


class TestVolkswagenPlatformConfigs:
  def test_spare_part_fw_pattern(self, subtests):
    # Relied on for determining if a FW is likely VW
    for platform, ecus in FW_VERSIONS.items():
      with subtests.test(platform=platform.value):
        for fws in ecus.values():
          for fw in fws:
            assert SPARE_PART_FW_PATTERN.match(fw) is not None, f"Bad FW: {fw}"

  def test_chassis_codes(self, subtests):
    for platform in CAR:
      with subtests.test(platform=platform.value):
        assert len(platform.config.wmis) > 0, "WMIs not set"
        assert len(platform.config.chassis_codes) > 0, "Chassis codes not set"
        assert all(CHASSIS_CODE_PATTERN.match(cc) for cc in \
                            platform.config.chassis_codes), "Bad chassis codes"

        # No two platforms should share chassis codes
        for comp in CAR:
          if platform == comp:
            continue
          assert set() == platform.config.chassis_codes & comp.config.chassis_codes, \
                           f"Shared chassis codes: {comp}"

  def test_custom_fuzzy_fingerprinting(self, subtests):
    all_radar_fw = list({fw for ecus in FW_VERSIONS.values() for fw in ecus[Ecu.fwdRadar, 0x757, None]})

    for platform in CAR:
      with subtests.test(platform=platform.name):
        for wmi in WMI:
          for chassis_code in platform.config.chassis_codes | {"00"}:
            vin = ["0"] * 17
            vin[0:3] = wmi
            vin[6:8] = chassis_code
            vin = "".join(vin)

            # Check a few FW cases - expected, unexpected
            for radar_fw in random.sample(all_radar_fw, 5) + [b'\xf1\x875Q0907572G \xf1\x890571', b'\xf1\x877H9907572AA\xf1\x890396']:
              should_match = ((wmi in platform.config.wmis and chassis_code in platform.config.chassis_codes) and
                              radar_fw in all_radar_fw)

              live_fws = {(0x757, None): [radar_fw]}
              matches = FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fws, vin, FW_VERSIONS)

              expected_matches = {platform} if should_match else set()
              assert expected_matches == matches, "Bad match"
