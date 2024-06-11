from collections import Counter
import math

from hypothesis import settings, given, strategies as st

import pytest

from cereal import car, messaging
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car import car_helpers, gen_empty_fingerprint
from openpilot.selfdrive.car.fw_versions import build_fw_dict
from openpilot.selfdrive.car.hyundai.carcontroller import CarController, get_safety_CP
from openpilot.selfdrive.car.hyundai.carstate import CarState
from openpilot.selfdrive.car.hyundai.hyundaican import create_acc_commands, hyundai_checksum
from openpilot.selfdrive.car.hyundai.hyundaicanfd import CanBus
from openpilot.selfdrive.car.hyundai.interface import CarInterface
from openpilot.selfdrive.car.hyundai.values import CAMERA_SCC_CAR, CANFD_CAR, CANFD_RADAR_SCC_CAR, CAN_GEARS, CAR, CCNC_CAR, CHECKSUM, DATE_FW_ECUS, DBC, \
                                                   HYBRID_CAR, EV_CAR, FW_QUERY_CONFIG, LEGACY_SAFETY_MODE_CAR, CANFD_FUZZY_WHITELIST, \
                                                   TACO_TORQUE_HACK_CARS, UNSUPPORTED_LONGITUDINAL_CAR, PLATFORM_CODE_ECUS, HYUNDAI_VERSION_REQUEST_LONG, \
                                                   HyundaiFlags, get_platform_codes, Buttons, CarControllerParams
from openpilot.selfdrive.car.hyundai.fingerprints import FINGERPRINTS, FW_VERSIONS
from openpilot.selfdrive.car.lateral import get_max_angle_vm
from openpilot.selfdrive.controls.lib.vehicle_model import VehicleModel
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda import Panda
from parameterized import parameterized

Ecu = car.CarParams.Ecu
ECU_NAME = {v: k for k, v in Ecu.schema.enumerants.items()}
FingerprintSource = car.CarParams.FingerprintSource
GearShifter = car.CarState.GearShifter

CANFD_EXPECTED_ECUS = {Ecu.fwdCamera, Ecu.fwdRadar}


class TestHyundaiAngleSteering:
  def setup_method(self):
    self.init_car(CAR.GENESIS_GV80_2025, lkas_alt=True)

  def init_car(self, car_model, lkas_alt):
    # with HDA II the command goes to the ADAS ECU, and without it to the MDPS, both on bus 0
    fingerprint = gen_empty_fingerprint()
    self.pt_bus, self.steer_msg, self.active_signal = 0, "LFA_ALT", "ADAS_ActvACILvl2Sta"
    if lkas_alt:
      fingerprint[2][0x110] = 32
      self.pt_bus, self.steer_msg, self.active_signal = 1, "LKAS_ALT", "LKAS_ANGLE_ACTIVE"
    CP = CarInterface.get_params(car_model, fingerprint, [], False, False)
    self.CI = CarInterface(CP, CarController, CarState)
    self.packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    self.parser = CANParser(DBC[CP.carFingerprint]["pt"], [(self.steer_msg, 0)], 0)

  def update(self, angle=0., torque=0, speed=20., mdps=None, other=()):
    wheel_speeds = {f"WHL_Spd{pos}Val": speed * CV.MS_TO_KPH for pos in ("FL", "FR", "RL", "RR")}
    msgs = [("WHEEL_SPEEDS", wheel_speeds), ("MDPS", {"STEERING_ANGLE_2": -angle, "STEERING_COL_TORQUE": torque, **(mdps or {})}), *other]
    can_msgs = [self.packer.make_can_msg(msg, self.pt_bus, values) for msg, values in msgs]
    return self.CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can_msgs)])

  def steer(self, angle, lat_active=True):
    CC = car.CarControl.new_message(enabled=True, latActive=lat_active)
    CC.actuators.steeringAngleDeg = angle
    actuators, sends = self.CI.apply(CC.as_reader(), 1)
    self.parser.update_strings([can_list_to_can_capnp(sends)])
    cmd = self.parser.vl[self.steer_msg]
    assert actuators.steeringAngleDeg == pytest.approx(cmd["ADAS_StrAnglReqVal"], abs=0.051)
    return cmd[self.active_signal] == 2, cmd["ADAS_StrAnglReqVal"], cmd["ADAS_ACIAnglTqRedcGainVal"]

  @pytest.mark.parametrize("release", [False, True])
  @pytest.mark.parametrize("lkas_alt", [False, True])
  def test_params(self, lkas_alt, release):
    Params().put_bool("IsReleaseBranch", release)

    for car_model in CAR:
      fingerprint = gen_empty_fingerprint()
      if lkas_alt:
        fingerprint[2][0x110] = 32
      car_fw = [car.CarParams.CarFw(ecu=Ecu.adas)] if lkas_alt else []
      CP = CarInterface.get_params(car_model, fingerprint, car_fw, True, False)

      angle = car_model in CAR.with_flags(HyundaiFlags.CANFD_ANGLE_STEERING)
      assert (CP.steerControlType == car.CarParams.SteerControlType.angle) == angle
      assert bool(CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_CANFD_ANGLE_STEERING) == angle
      if angle:
        # with stock longitudinal only, and only on the cars with the alternative LKA steering message, or with ccNC and without HDA II
        assert not CP.experimentalLongitudinalAvailable
        ccnc = bool(CP.flags & HyundaiFlags.CCNC)
        assert not (ccnc and lkas_alt)
        assert CP.dashcamOnly == (release or not (ccnc or lkas_alt)), car_model

  def test_lateral_accel_limit(self):
    # safety limits them all as one car, which has to be the one that turns the most at the same angle
    VM = VehicleModel(get_safety_CP())
    cars = [CarInterface.get_non_essential_params(car_model) for car_model in CAR.with_flags(HyundaiFlags.CANFD_ANGLE_STEERING)]

    # an EV6 can be a GT, which steers quicker
    ev6_gt = CarInterface.get_non_essential_params(CAR.KIA_EV6)
    ev6_gt.steerRatio = 12.56

    for CP in (*cars, ev6_gt):
      params = CarControllerParams(CP)
      for speed in range(1, 41):
        angle = math.radians(get_max_angle_vm(speed, VM, params))
        lateral_accel = VehicleModel(CP).calc_curvature(angle, speed, 0) * speed ** 2
        assert lateral_accel <= params.ANGLE_LIMITS.MAX_LATERAL_ACCEL, (CP.carFingerprint, CP.steerRatio, speed)

  def test_car_state(self):
    # the MDPS's own angle is the one it steers by
    CS = self.update(angle=5., other=[("STEERING_SENSORS", {"STEERING_ANGLE": -6.5})])
    assert CS.steeringAngleDeg == pytest.approx(5.)
    assert not CS.steerFaultTemporary and not CS.leftBlinker and not CS.rightBlinker

    for fault in ("MDPS_ADAS_AciFltSig_Lv2", "LKA_FAULT"):
      assert self.update(mdps={fault: 1}).steerFaultTemporary
      assert not self.update().steerFaultTemporary

    CS = self.update(other=[("BLINKERS", {"LEFT_LAMP_ALT": 1})])
    assert CS.leftBlinker and not CS.rightBlinker
    assert self.update(other=[("BLINKERS", {"RIGHT_LAMP_ALT": 1})]).rightBlinker

  def test_command(self):
    # while not steering, and once more after that, it's the wheel's angle with no torque
    self.update(angle=5.)
    for lat_active in (False, True):
      active, angle, gain = self.steer(8., lat_active)
      assert (active, round(angle, 1), gain) == (False, 5., 0)

    # then the wheel is turned to the wanted angle, with the torque easing in
    for _ in range(300):
      self.update(angle=angle)
      gain_last = gain
      active, angle, gain = self.steer(8.)
      assert active and gain_last - 0.005 < gain < gain_last + 0.005
    assert angle == pytest.approx(8., abs=0.051)
    assert gain > 0.8

    # which gives way to the driver, for as long as they turn against it
    for torque, low, high in ((800, 0.1, 0.35), (0, 0.8, 1)):
      for _ in range(300):
        self.update(angle=angle, torque=torque)
        active, _, gain = self.steer(8.)
        assert active
      assert low < gain < high

    # and stops at once
    assert self.steer(8., lat_active=False)[::2] == (False, 0)

  def test_command_lfa_alt(self):
    self.init_car(CAR.HYUNDAI_SANTA_FE_HEV_5TH_GEN, lkas_alt=False)
    self.test_command()

    # no ADAS ECU caps the angle, so the command never holds more than one would send, here at a speed where more is allowed
    angle = 0.
    for _ in range(200):
      self.update(angle=angle, speed=5.)
      active, angle, _ = self.steer(1000.)
    assert active and angle == pytest.approx(119.9)

    self.update(angle=300., speed=5.)
    active, angle, _ = self.steer(0., lat_active=False)
    assert not active and angle == pytest.approx(119.9)

  def test_waits_for_the_driver(self):
    # engaging while the driver steers, it waits for the wheel to be let go
    for lat_active in (False, True):
      for _ in range(10):
        self.update(angle=5., torque=400)
        assert not self.steer(0., lat_active)[0]

    # and to be back inside the lateral accel limit, which is 23 degrees at this speed
    for _ in range(20):
      self.update(angle=30.)
      assert not self.steer(0.)[0]

    for steering in (False, True, True):
      self.update(angle=20.)
      assert self.steer(0.)[0] == steering


class TestHyundaiFingerprint:
  @pytest.mark.parametrize("cam_bus", [2, 6])
  @pytest.mark.parametrize("address, ecu, hda2, longitudinal", [
    (0x12A, Ecu.fwdCamera, False, True),
    (0x12A, Ecu.adas, True, True),
    (0x50, Ecu.fwdCamera, True, False),
    (0x50, Ecu.adas, True, True),
    (0x110, Ecu.fwdCamera, True, False),
    (0x110, Ecu.adas, True, True),
  ])
  def test_feature_detection(self, cam_bus, address, ecu, hda2, longitudinal):
    fingerprint = gen_empty_fingerprint()
    fingerprint[cam_bus][address] = 16
    car_fw = [car.CarParams.CarFw(ecu=ecu)]

    CP = CarInterface.get_params(CAR.KIA_EV6, fingerprint, car_fw, True, False)

    assert bool(CP.flags & HyundaiFlags.CANFD_HDA2) == hda2
    assert CP.openpilotLongitudinalControl == longitudinal

  def test_ccnc(self):
    # ccNC is handled without HDA II, with stock longitudinal only
    for car_model in CAR:
      CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], True, False)
      ccnc = car_model in CCNC_CAR
      assert bool(CP.flags & HyundaiFlags.CCNC) == ccnc
      assert bool(CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_CANFD_CCNC) == ccnc
      assert not (ccnc and (CP.openpilotLongitudinalControl or CP.dashcamOnly))

    # with HDA II only the Kona Electric, the 2025 Carnival, and the cars steered by angle are supported
    for car_model in CCNC_CAR - set(TACO_TORQUE_HACK_CARS.values()):
      for lka_msg in (0x50, 0x110):
        fingerprint = gen_empty_fingerprint()
        fingerprint[CanBus(None, fingerprint).CAM][lka_msg] = 32
        CP = CarInterface.get_params(car_model, fingerprint, [car.CarParams.CarFw(ecu=Ecu.adas)], True, False)
        angle = CP.flags & HyundaiFlags.CANFD_ANGLE_STEERING
        assert CP.dashcamOnly != (lka_msg == 0x110 if angle else car_model in (CAR.HYUNDAI_KONA_EV_2ND_GEN, CAR.KIA_CARNIVAL_2025))
        assert not CP.experimentalLongitudinalAvailable
        assert not CP.flags & HyundaiFlags.CCNC
        assert not CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_CANFD_CCNC

  def test_ccnc_blinkers(self):
    for car_model in CCNC_CAR:
      for hda2 in (True, False):
        fingerprint = gen_empty_fingerprint()
        if hda2:
          fingerprint[CanBus(None, fingerprint).CAM][0x50] = 16
        CP = CarInterface.get_params(car_model, fingerprint, [], False, False)
        CI = CarInterface(CP, CarController, CarState)

        blinkers = CANPacker(DBC[CP.carFingerprint]["pt"]).make_can_msg("BLINKERS", CanBus(CP).ECAN, {"LEFT_LAMP_ALT": 1})
        CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([blinkers])])
        assert CS.leftBlinker and not CS.rightBlinker, car_model

  @pytest.mark.parametrize("car_model, steer_addr, mdps_status", [(CAR.HYUNDAI_SANTA_FE_5TH_GEN, 0xCB, (1, 1, 0)), (CAR.KIA_CARNIVAL_2025, 0x12A, (2, 0, 1))])
  def test_ccnc_messages(self, car_model, steer_addr, mdps_status):
    CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], False, False)
    CAN = CanBus(CP)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("CCNC_0x161", 0), ("CCNC_0x162", 0)], CAN.ECAN)
    parser_cam = CANParser(DBC[CP.carFingerprint]["pt"], [("MDPS", 0)], CAN.CAM)
    warning_sigs = {msg: {sig: 1 for sig in parser.vl[msg] if sig.startswith(("ALERTS_", "DAW_ICON", "FAULT_", "SOUNDS_"))}
                    for msg in ("CCNC_0x161", "CCNC_0x162")}

    for frame in range(10):
      # the camera sends its HUD at 20 Hz, here with a count skipped
      first, counter = frame < 5, 7 if frame < 5 else 9
      msgs = [packer.make_can_msg("MDPS", CAN.ECAN, {"COUNTER": 42, "MDPS_LkaToiActvSta": 1, "STEERING_COL_TORQUE": 120,
                                                     "MDPS_ADASAciActvSta_Lv2": 2})]
      if frame % 5 == 0:
        msgs += [packer.make_can_msg("CCNC_0x161", CAN.CAM, {"COUNTER": counter, "SETSPEED_SPEED": 45} | warning_sigs["CCNC_0x161"]),
                 packer.make_can_msg("CCNC_0x162", CAN.CAM, {"COUNTER": counter, "SPEEDLIMIT": 40} | warning_sigs["CCNC_0x162"])]
      CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(msgs)])
      _, sends = CI.apply(car.CarControl.new_message(latActive=first).as_reader(), 1)
      sendcan = can_list_to_can_capnp(sends, msgtype="sendcan")
      parser.update_strings([sendcan], sendcan=True)
      parser_cam.update_strings([sendcan], sendcan=True)

      # the camera gets the MDPS status with the interface openpilot steers by idle, counted on its own
      mdps = parser_cam.vl["MDPS"]
      assert (mdps["MDPS_ADASAciActvSta_Lv2"], mdps["MDPS_LkaToiActvSta"], mdps["MDPS_LkaToiUnblSta"]) == mdps_status
      assert (mdps["COUNTER"], mdps["STEERING_COL_TORQUE"]) == (frame, 120)

      # the HUD is sent at the camera's rate, in place of LFAHDA_CLUSTER
      addrs = {addr for addr, _, _, bus in sends if bus == CAN.ECAN}
      assert addrs == ({steer_addr, 0x161, 0x162} if frame % 5 == 0 else {steer_addr})

      # it keeps the camera's counters and content, with the lane keeping icons following openpilot
      hud, hud_162 = parser.vl["CCNC_0x161"], parser.vl["CCNC_0x162"]
      assert (hud["COUNTER"], hud["SETSPEED_SPEED"], hud_162["COUNTER"], hud_162["SPEEDLIMIT"]) == (counter, 45, counter, 40)
      assert (hud["LKA_ICON"], hud["LFA_ICON"], hud["LANELINE_LEFT"], hud["CENTERLINE"]) == ((4, 2, 6, 1) if first else (3, 0, 0, 0))

      # the camera's warnings reach the cluster, with openpilot steering or not
      for msg, sigs in warning_sigs.items():
        assert {sig: parser.vl[msg][sig] for sig in sigs} == sigs

  def test_can_canfd_blended(self):
    # with stock longitudinal only
    for car_model in CAR:
      CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], True, False)
      blended = car_model == CAR.HYUNDAI_PALISADE_2023
      assert bool(CP.flags & HyundaiFlags.CAN_CANFD_BLENDED) == blended
      assert bool(CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_CAN_CANFD_BLENDED) == blended
      assert not (blended and (CP.openpilotLongitudinalControl or CP.dashcamOnly))

    # with HDA II, the car's messages are on bus 1
    for hda2, pt_bus in ((False, 0), (True, 1)):
      fingerprint = gen_empty_fingerprint()
      fingerprint[pt_bus][0x58b] = 8
      if hda2:
        fingerprint[2][0x50] = 16
      CP = CarInterface.get_params(CAR.HYUNDAI_PALISADE_2023, fingerprint, [], True, False)
      assert bool(CP.flags & HyundaiFlags.CANFD_HDA2) == hda2
      assert bool(CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_CANFD_HDA2) == hda2
      assert CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_ALT_LIMITS
      assert CP.enableBsm
      assert not (CP.openpilotLongitudinalControl or CP.dashcamOnly)

    # the alternative HDA II steering message is not supported yet
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x110] = 32
    assert CarInterface.get_params(CAR.HYUNDAI_PALISADE_2023, fingerprint, [], True, False).dashcamOnly

  @pytest.mark.parametrize("bus", [0, 4])  # a comma 3 with the CAN FD kit has the car's buses 4 higher
  def test_can_canfd_blended_hda2_messages(self, bus):
    fingerprint = gen_empty_fingerprint()
    fingerprint[bus + 2][0x50] = 16
    CP = CarInterface.get_params(CAR.HYUNDAI_PALISADE_2023, fingerprint, [], False, False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("LKAS", 0), ("CAM_0x2a4", 0)], bus)
    parser_pt = CANParser(DBC[CP.carFingerprint]["pt"], [("CLU11", 0)], bus + 1)
    assert len(CP.safetyConfigs) == 1 + bus // 4
    assert not CarInterface.get_params(CAR.HYUNDAI_SONATA, fingerprint, [], False, False).flags & HyundaiFlags.CANFD_HDA2

    CC = car.CarControl.new_message(enabled=True, latActive=True)
    CC.actuators.steer = 1.
    msgs = [packer.make_can_msg("SCC12", bus + 1, {"ACCMode": 1}),
            packer.make_can_msg("CAM_0x2a4", bus + 2, {"COUNTER": 100, "LEFT_LANE_LINE": 1, "RIGHT_LANE_LINE": 1, "BYTE20": 7})]
    assert CI.update(CC, [can_list_to_can_capnp(msgs)]).cruiseState.enabled

    _, sends = CI.apply(CC.as_reader(), 1)
    assert {(addr, len(dat), send_bus) for addr, _, dat, send_bus in sends} == {(0x50, 16, bus), (0x2A4, 24, bus)}
    parser.update_strings([can_list_to_can_capnp(sends)])
    lkas, suppress_lfa = parser.vl["LKAS"], parser.vl["CAM_0x2a4"]
    assert (lkas["TORQUE_REQUEST"], lkas["STEER_REQ"], lkas["LKA_ICON"]) == (2, 1, 2)
    # the ADAS ECU gets the camera's message without its lane lines
    assert (suppress_lfa["COUNTER"], suppress_lfa["LEFT_LANE_LINE"], suppress_lfa["RIGHT_LANE_LINE"], suppress_lfa["BYTE20"]) == (100, 0, 0, 7)

    # buttons are sent on the car's bus
    CC.cruiseControl.cancel = True
    sends = [send for _ in range(20) for send in CI.apply(CC.as_reader(), 1)[1]]
    parser_pt.update_strings([can_list_to_can_capnp(sends)])
    assert parser_pt.vl["CLU11"]["CF_Clu_CruiseSwState"] == Buttons.CANCEL

  def test_can_canfd_blended_messages(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x485] = 8
    CP = CarInterface.get_params(CAR.HYUNDAI_PALISADE_2023, fingerprint, [], False, False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("LFAHDA_MFC", 0), ("LKAS11", 0)], 0)

    CC = car.CarControl.new_message(enabled=True, latActive=True)
    CC.actuators.steer = 1.
    for frame in range(20):
      scc12 = packer.make_can_msg("SCC12", 0, {"MainMode_ACC": 1, "ACCMode": 1, "VSetDis": 36})
      CS = CI.update(CC, [can_list_to_can_capnp([scc12])])
      assert CS.cruiseState.available and CS.cruiseState.enabled
      assert CS.cruiseState.speed == pytest.approx(10.)

      _, sends = CI.apply(CC.as_reader(), 1)
      assert {(addr, len(dat), bus) for addr, _, dat, bus in sends} == {(0x340, 8, 0)} | ({(0x485, 8, 0)} if frame % 5 == 0 else set())
      parser.update_strings([can_list_to_can_capnp(sends)])
      lfahda, lkas11 = parser.vl["LFAHDA_MFC"], parser.vl["LKAS11"]
      assert (lkas11["CR_Lkas_StrToqReq"], lkas11["CF_Lkas_ActToi"], lkas11["CF_Lkas_MsgCount"]) == (2 * (frame + 1), 1, frame % 15)
      assert (lfahda["LFA_Icon_State"], lfahda["COUNTER"]) == (2, frame // 5)

  @pytest.mark.parametrize("car_model, experimental_long, fca11, sent", [(CAR.GENESIS_G80, False, True, False), (CAR.GENESIS_G90, False, False, False),
                                                                         (CAR.GENESIS_G90, False, True, True), (CAR.GENESIS_G90, True, True, False)])
  def test_mdps12_copy(self, car_model, experimental_long, fca11, sent):
    # the camera of a G90 with FCA11 gets the MDPS status with the torque interface idle, counted on its own, with stock longitudinal only
    fingerprint = gen_empty_fingerprint()
    if fca11:
      fingerprint[0][0x38D] = 8

    CP = CarInterface.get_params(car_model, fingerprint, [], experimental_long, False)
    assert CP.openpilotLongitudinalControl == experimental_long
    assert bool(CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_SEND_MDPS12) == sent

    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("MDPS12", 0)], 0)
    parser_cam = CANParser(DBC[CP.carFingerprint]["pt"], [("MDPS12", 0)], 2)

    for frame in range(257):
      mdps12 = can_list_to_can_capnp([packer.make_can_msg("MDPS12", 0, {"CR_Mdps_StrColTq": frame, "CF_Mdps_Def": 1, "CF_Mdps_ToiActive": 1,
                                                                        "CF_Mdps_ToiFlt": 1, "CF_Mdps_FailStat": 1, "CF_Mdps_MsgCount2": 42,
                                                                        "CF_Mdps_Chksum2": 7, "CF_Mdps_SErr": 1, "CR_Mdps_StrTq": 1.5,
                                                                        "CR_Mdps_OutTq": 30})])
      CI.update(car.CarControl.new_message(), [mdps12])
      _, sends = CI.apply(car.CarControl.new_message(latActive=frame % 2 == 0).as_reader(), 1)
      copies = [(bus, dat) for addr, _, dat, bus in sends if addr == 0x251]
      assert [bus for bus, _ in copies] == ([2] if sent else [])

      if sent:
        dat = copies[0][1]
        parser.update_strings([mdps12])
        parser_cam.update_strings([can_list_to_can_capnp(sends)])
        assert parser_cam.vl["MDPS12"] == parser.vl["MDPS12"] | {"CF_Mdps_ToiActive": 0, "CF_Mdps_ToiUnavail": 1, "CF_Mdps_MsgCount2": frame % 256,
                                                                 "CF_Mdps_Chksum2": sum(dat[:3] + dat[4:]) % 256}

  def test_canfd_hybrid(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][0xFA] = 32

    CP = CarInterface.get_params(CAR.KIA_SPORTAGE_5TH_GEN, fingerprint, [], False, False)

    assert CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_HYBRID_GAS

  def test_niro_phev_2020_features(self):
    fingerprint = gen_empty_fingerprint()
    older = CarInterface.get_params(CAR.KIA_NIRO_PHEV, fingerprint, [], True, False)
    premium_2020 = CarInterface.get_params(CAR.KIA_NIRO_PHEV_2020, fingerprint, [], True, False)

    assert older.minSteerSpeed > 10.
    assert not older.experimentalLongitudinalAvailable

    assert premium_2020.minSteerSpeed == 0.
    assert not premium_2020.experimentalLongitudinalAvailable
    assert not premium_2020.openpilotLongitudinalControl

    assert CarControllerParams(older).STEER_MAX == 255
    assert CarControllerParams(premium_2020).STEER_MAX == 255

  def test_can_features(self):
    # Test no EV/HEV in any gear lists (should all use ELECT_GEAR)
    assert set.union(*CAN_GEARS.values()) & (HYBRID_CAR | EV_CAR) == set()

    # Test CAN FD car not in CAN feature lists
    can_specific_feature_list = set.union(*CAN_GEARS.values(), *CHECKSUM.values(), LEGACY_SAFETY_MODE_CAR, UNSUPPORTED_LONGITUDINAL_CAR, CAMERA_SCC_CAR)
    for car_model in CANFD_CAR:
      assert car_model not in can_specific_feature_list, "CAN FD car unexpectedly found in a CAN feature list"

  def test_hybrid_ev_sets(self):
    assert HYBRID_CAR & EV_CAR == set(), "Shared cars between hybrid and EV"
    assert CANFD_CAR & HYBRID_CAR == set(), "Hard coding CAN FD cars as hybrid is no longer supported"

  def test_canfd_ecu_whitelist(self):
    # Asserts only expected Ecus can exist in database for CAN-FD cars
    for car_model in CANFD_CAR - set(TACO_TORQUE_HACK_CARS.values()):
      ecus = {fw[0] for fw in FW_VERSIONS[car_model].keys()}
      ecus_not_in_whitelist = ecus - CANFD_EXPECTED_ECUS
      ecu_strings = ", ".join([f"Ecu.{ECU_NAME[ecu]}" for ecu in ecus_not_in_whitelist])
      assert len(ecus_not_in_whitelist) == 0, \
                       f"{car_model}: Car model has unexpected ECUs: {ecu_strings}"

  def test_blacklisted_parts(self, subtests):
    # Asserts no ECUs known to be shared across platforms exist in the database.
    # Tucson having Santa Cruz camera and EPS for example
    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        if car_model in (CAR.HYUNDAI_SANTA_CRUZ_1ST_GEN, CAR.HYUNDAI_TUCSON_4TH_GEN_US):
          pytest.skip("Skip checking Santa Cruz for its parts")

        for code, _ in get_platform_codes(ecus[(Ecu.fwdCamera, 0x7c4, None)]):
          if b"-" not in code:
            continue
          part = code.split(b"-")[1]
          assert not part.startswith(b'CW'), "Car has bad part number"

  def test_correct_ecu_response_database(self, subtests):
    """
    Assert standard responses for certain ECUs, since they can
    respond to multiple queries with different data
    """
    expected_fw_prefix = HYUNDAI_VERSION_REQUEST_LONG[1:]
    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        for ecu, fws in ecus.items():
          assert all(fw.startswith(expected_fw_prefix) for fw in fws), \
                          f"FW from unexpected request in database: {(ecu, fws)}"

  @settings(max_examples=100)
  @given(data=st.data())
  def test_platform_codes_fuzzy_fw(self, data):
    """Ensure function doesn't raise an exception"""
    fw_strategy = st.lists(st.binary())
    fws = data.draw(fw_strategy)
    get_platform_codes(fws)

  def test_expected_platform_codes(self, subtests):
    # Ensures we don't accidentally add multiple platform codes for a car unless it is intentional
    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        for ecu, fws in ecus.items():
          if ecu[0] not in PLATFORM_CODE_ECUS:
            continue

          # Third and fourth character are usually EV/hybrid identifiers
          codes = {code.split(b"-")[0][:2] for code, _ in get_platform_codes(fws)}
          if car_model in (CAR.HYUNDAI_PALISADE, CAR.HYUNDAI_PALISADE_2023):
            assert codes == {b"LX", b"ON"}, f"Car has unexpected platform codes: {car_model} {codes}"
          elif car_model == CAR.HYUNDAI_KONA_EV and ecu[0] == Ecu.fwdCamera:
            assert codes == {b"OE", b"OS"}, f"Car has unexpected platform codes: {car_model} {codes}"
          else:
            assert len(codes) == 1, f"Car has multiple platform codes: {car_model} {codes}"

  # Tests for platform codes, part numbers, and FW dates which Hyundai will use to fuzzy
  # fingerprint in the absence of full FW matches:
  def test_platform_code_ecus_available(self, subtests):
    # TODO: add queries for these non-CAN FD cars to get EPS
    no_eps_platforms = CANFD_CAR | {CAR.KIA_SORENTO, CAR.KIA_OPTIMA_G4, CAR.KIA_OPTIMA_G4_FL, CAR.KIA_OPTIMA_H, CAR.KIA_K7_2017,
                                    CAR.KIA_OPTIMA_H_G4_FL, CAR.HYUNDAI_SONATA_LF, CAR.HYUNDAI_TUCSON, CAR.GENESIS_G90, CAR.GENESIS_G80, CAR.HYUNDAI_ELANTRA,
                                    CAR.HYUNDAI_SONATA_LF_HYBRID}
    # Its EPS answers, but only one version is known, and the camera and radar already tell the car apart
    no_eps_platforms |= {CAR.GENESIS_G70_2026}

    # Asserts ECU keys essential for fuzzy fingerprinting are available on all platforms
    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        for platform_code_ecu in PLATFORM_CODE_ECUS:
          if platform_code_ecu in (Ecu.fwdRadar, Ecu.eps) and car_model == CAR.HYUNDAI_GENESIS:
            continue
          if platform_code_ecu == Ecu.eps and car_model in no_eps_platforms:
            continue
          assert platform_code_ecu in [e[0] for e in ecus]

  def test_fw_format(self, subtests):
    # Asserts:
    # - every supported ECU FW version returns one platform code
    # - every supported ECU FW version has a part number
    # - expected parsing of ECU FW dates

    for car_model, ecus in FW_VERSIONS.items():
      with subtests.test(car_model=car_model.value):
        for ecu, fws in ecus.items():
          if ecu[0] not in PLATFORM_CODE_ECUS:
            continue

          codes = set()
          for fw in fws:
            result = get_platform_codes([fw])
            assert 1 == len(result), f"Unable to parse FW: {fw}"
            codes |= result

          if ecu[0] not in DATE_FW_ECUS:
            assert all(date is None for _, date in codes)
          else:
            assert all(date is not None for _, date in codes)

          if car_model == CAR.HYUNDAI_GENESIS:
            pytest.skip("No part numbers for car model")

          # Hyundai places the ECU part number in their FW versions, assert all parsable
          # Some examples of valid formats: b"56310-L0010", b"56310L0010", b"56310/M6300"
          assert all(b"-" in code for code, _ in codes), \
                          f"FW does not have part number: {fw}"

  def test_platform_codes_spot_check(self):
    # Asserts basic platform code parsing behavior for a few cases
    results = get_platform_codes([b"\xf1\x00DH LKAS 1.1 -150210"])
    assert results == {(b"DH", b"150210")}

    # Some cameras and all radars do not have dates
    results = get_platform_codes([b"\xf1\x00AEhe SCC H-CUP      1.01 1.01 96400-G2000         "])
    assert results == {(b"AEhe-G2000", None)}

    results = get_platform_codes([b"\xf1\x00CV1_ RDR -----      1.00 1.01 99110-CV000         "])
    assert results == {(b"CV1-CV000", None)}

    # Some cameras have a three character code instead of a date
    results = get_platform_codes([
      b"\xf1\x00NX4 FR_CMR AT EUR LHD 1.00 2.02 99211-N9000 14E",
      b"\xf1\x00OS9 LKAS AT USA LHD 1.00 1.00 95740-J9300 g21",
    ])
    assert results == {(b"NX4-N9000", b"14E"), (b"OS9-J9300", b"g21")}

    results = get_platform_codes([
      b"\xf1\x00DH LKAS 1.1 -150210",
      b"\xf1\x00AEhe SCC H-CUP      1.01 1.01 96400-G2000         ",
      b"\xf1\x00CV1_ RDR -----      1.00 1.01 99110-CV000         ",
    ])
    assert results == {(b"DH", b"150210"), (b"AEhe-G2000", None), (b"CV1-CV000", None)}

    results = get_platform_codes([
      b"\xf1\x00LX2 MFC  AT USA LHD 1.00 1.07 99211-S8100 220222",
      b"\xf1\x00LX2 MFC  AT USA LHD 1.00 1.08 99211-S8100 211103",
      b"\xf1\x00ON  MFC  AT USA LHD 1.00 1.01 99211-S9100 190405",
      b"\xf1\x00ON  MFC  AT USA LHD 1.00 1.03 99211-S9100 190720",
    ])
    assert results == {(b"LX2-S8100", b"220222"), (b"LX2-S8100", b"211103"),
                               (b"ON-S9100", b"190405"), (b"ON-S9100", b"190720")}

  def test_fuzzy_dates(self):
    # An unlisted camera has to have a date or a three character code within the listed ones
    for car_model, camera, dates in (
      # A51 to A54 are listed
      (CAR.HYUNDAI_ELANTRA_GT_I30, b"\xf1\x00PD  LKAS AT EUR LHD 1.00 1.09 95740-G3000 ",
       {b"A50": False, b"A51": True, b"A52": True, b"A54": True, b"A55": False}),
      # 190422 to 211223 are listed
      (CAR.HYUNDAI_SONATA, b"\xf1\x00DN8 MFC  AT EUR LHD 1.00 1.09 99211-L0000 ",
       {b"190421": False, b"190422": True, b"200101": True, b"211223": True, b"211224": False, b"20A": False}),
    ):
      live_fw = {ecu[1:]: set(fws) for ecu, fws in FW_VERSIONS[car_model].items()}
      for date, expected in dates.items():
        live_fw[(0x7c4, None)] = {camera + date}
        matches = FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS)
        assert matches == ({car_model} if expected else set()), date

  def test_fuzzy_excluded_platforms(self):
    # Asserts a list of platforms that will not fuzzy fingerprint with platform codes due to them being shared.
    # This list can be shrunk as we combine platforms and detect features
    excluded_platforms = {
      CAR.GENESIS_G70,            # shared platform code, part number, and date
      CAR.GENESIS_G70_2020,
    }
    excluded_platforms |= CANFD_CAR - EV_CAR - CANFD_FUZZY_WHITELIST  # shared platform codes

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
        platforms_with_shared_codes.add(platform)

    assert platforms_with_shared_codes == excluded_platforms - set(TACO_TORQUE_HACK_CARS.values())


class TestHyundaiCancelButton:
  def setup_car(self, candidate, addresses):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0] = addresses

    CI = CarInterface(CarInterface.get_params(candidate, fingerprint, [], False, False), CarController, CarState)
    CI.update(car.CarControl.new_message(), [])

    return CI

  def cancel(self, CI, cancel, frames, message):
    CC = car.CarControl.new_message()
    CC.cruiseControl.cancel = cancel

    return [frame for frame in range(frames) if message in [address for address, *_ in CI.apply(CC.as_reader(), 0)[1]]]

  @pytest.mark.parametrize("candidate, addresses, message, sent", [
    (CAR.HYUNDAI_IONIQ_5, {}, 0x1A0, [0, 26]),  # CANFD_ALT_BUTTONS, canceled with the ACC message
    (CAR.HYUNDAI_IONIQ_5, {0x1CF: 8}, 0x1CF, [10]),
    (CAR.HYUNDAI_SONATA, {}, 0x4F1, list(range(10, 30))),
  ])
  def test_delay(self, candidate, addresses, message, sent):
    CI = self.setup_car(candidate, addresses)

    assert self.cancel(CI, False, 50, message) == []
    assert self.cancel(CI, True, 30, message) == sent

  def test_released(self):
    CI = self.setup_car(CAR.HYUNDAI_SONATA, {})

    for _ in range(2):
      assert self.cancel(CI, True, 10, 0x4F1) == []
      assert self.cancel(CI, False, 1, 0x4F1) == []


class TestHyundaiCanfdButtons:
  # only the 2025 Carnival is known to lack CRUISE_BUTTONS, which can be quiet while fingerprinting on the others
  @pytest.mark.parametrize("car_model, messages, alt_buttons", [
    (CAR.HYUNDAI_IONIQ_5, {}, False),
    (CAR.KIA_CARNIVAL_2025, {}, True),
    (CAR.KIA_CARNIVAL_2025, {0x1CF: 8}, False),
  ])
  def test_hda2_alt_buttons(self, car_model, messages, alt_buttons):
    CP = CarInterface.get_params(car_model, gen_empty_fingerprint() | {1: messages, 2: {0x50: 16}}, [], False, False)

    assert bool(CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_CANFD_ALT_BUTTONS) == alt_buttons

  @pytest.mark.parametrize("control, button", [("cancel", Buttons.CANCEL), ("resume", Buttons.RES_ACCEL)])
  def test_hda2_alt_buttons_messages(self, control, button):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x110] = 32
    CP = CarInterface.get_params(CAR.KIA_CARNIVAL_2025, fingerprint, [], False, False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("CRUISE_BUTTONS_ALT", 0)], 1)

    car_values = {sig: 1 for sig in parser.vl["CRUISE_BUTTONS_ALT"] if sig != "CHECKSUM"} | {"COUNTER": 255, "CRUISE_BUTTONS": 0}
    CC = car.CarControl.new_message(cruiseControl={control: True})
    CI.update(CC, [can_list_to_can_capnp([packer.make_can_msg("CRUISE_BUTTONS_ALT", 1, car_values)])])
    sends = [send for _ in range(30) for send in CI.apply(CC.as_reader(), 1)[1]]

    # everything but the button and the counter is as the car sent it
    parser.update_strings([can_list_to_can_capnp(sends)])
    sent_values = car_values | {"COUNTER": 0, "CRUISE_BUTTONS": button}
    assert {sig: parser.vl["CRUISE_BUTTONS_ALT"][sig] for sig in sent_values} == sent_values

  def test_paused_message(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][0x1CF] = 8

    CP = CarInterface.get_params(CAR.HYUNDAI_IONIQ_5, fingerprint, [], False, False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    for frame in range(1, 51):
      # The ECU stops sending the buttons for half a second
      can = [packer.make_can_msg(name, 0, {}) for name in CI.cp.vl if isinstance(name, str) and (name != "CRUISE_BUTTONS" or frame == 1)]

      msg = messaging.new_message("can", len(can))
      msg.logMonoTime = frame * 10_000_000
      msg.can = [{"address": address, "dat": dat, "src": bus} for address, _, dat, bus in can]

      CI.update(car.CarControl.new_message(), [msg.to_bytes()])

    assert CI.cp.can_valid


class TestHyundaiCanfdGears:
  @pytest.mark.parametrize("message, address, gear", [("GEAR_ALT", 0x40, 5), ("GEAR_ALT_2", 0x70, 5), ("GEAR_SHIFTER", 0x130, 4)])
  def test_combustion_cars(self, message, address, gear):
    CP = CarInterface.get_params(CAR.KIA_K8_HEV_1ST_GEN, gen_empty_fingerprint() | {1: {address: 32}, 2: {0x50: 16}}, [], False, False)
    CI = CarInterface(CP, CarController, CarState)

    gear_message = CANPacker(DBC[CP.carFingerprint]["pt"]).make_can_msg(message, 1, {"GEAR": gear})
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([gear_message])])

    assert CS.gearShifter == GearShifter.drive

  @pytest.mark.parametrize("message, address, gear", [("ACCELERATOR", 0x35, 5), ("GEAR_SHIFTER", 0x130, 4)])
  def test_electric_cars(self, message, address, gear):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][address] = 32

    CP = CarInterface.get_params(CAR.GENESIS_GV70_ELECTRIFIED_1ST_GEN, fingerprint, [], False, False)
    CI = CarInterface(CP, CarController, CarState)

    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    messages = [packer.make_can_msg("ACCELERATOR", 0, {"GEAR": 7}), packer.make_can_msg(message, 0, {"GEAR": gear})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(messages)])

    assert CS.gearShifter == GearShifter.drive


class TestHyundaiFuelCell:
  def test_gas_and_gear(self):
    CP = CarInterface.get_params(CAR.HYUNDAI_NEXO_1ST_GEN, gen_empty_fingerprint(), [], False, False)
    CI = CarInterface(CP, CarController, CarState)

    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    messages = [packer.make_can_msg("EMS20", 0, {"HYDROGEN_GEAR_SHIFTER": 5}), packer.make_can_msg("FCEV_ACCELERATOR", 0, {"ACCELERATOR_PEDAL": 1})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(messages)])

    assert CS.gasPressed
    assert CS.gearShifter == GearShifter.drive
    assert CP.safetyConfigs[0].safetyParam == Panda.FLAG_HYUNDAI_FCEV_GAS


class TestHyundaiLaneIcons:
  @pytest.mark.parametrize("candidate", [CAR.KIA_CEED_PHEV, CAR.KIA_NIRO_PHEV_2022])
  def test_individual_lanes(self, candidate):
    CI = CarInterface(CarInterface.get_params(candidate, gen_empty_fingerprint(), [], False, False), CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    parser = CANParser(DBC[candidate]["pt"], [("LKAS11", 0)], 0)

    CC = car.CarControl.new_message()
    CC.hudControl.leftLaneVisible = True
    CC.hudControl.rightLaneVisible = True
    CC.hudControl.visualAlert = car.CarControl.HUDControl.VisualAlert.steerRequired

    _, sends = CI.apply(CC.as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert parser.vl["LKAS11"]["CF_Lkas_LdwsActivemode"] == 3
    assert parser.vl["LKAS11"]["CF_Lkas_SysWarning"] == 4

  @pytest.mark.parametrize("candidate, length", [(CAR.HYUNDAI_ELANTRA_2024, 8), (CAR.HYUNDAI_KONA_EV_2022, 4)])
  def test_lfahda_mfc_length(self, candidate, length):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x485] = length

    CP = CarInterface.get_params(candidate, fingerprint, [], False, False)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])

    _, sends = CI.apply(car.CarControl.new_message().as_reader(), 0)

    assert [len(dat) for address, _, dat, _ in sends if address == 0x485] == [length]
    assert bool(CP.safetyConfigs[0].safetyParam & Panda.FLAG_HYUNDAI_CAN_REFRESH_MSGS) == (length == 8)


class TestHyundaiLongitudinal:
  def messages_sent(self, CP):
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    CC = car.CarControl.new_message().as_reader()

    return Counter((address, bus) for frame in range(100) for address, _, _, bus in CI.apply(CC, frame * 10_000_000)[1])

  # openpilot longitudinal turns off the radar and its emergency braking, so one message has to tell the car that AEB is disabled
  @pytest.mark.parametrize("candidate, fca11, addresses", [
    (CAR.GENESIS_G80, False, set()),
    (CAR.GENESIS_G90, False, {0x483}),
    (CAR.HYUNDAI_SONATA, True, {0x38D, 0x483}),
  ])
  def test_aeb_disabled_status(self, candidate, fca11, addresses):
    fingerprint = gen_empty_fingerprint()
    if fca11:
      fingerprint[0][0x38D] = 8

    CP = CarInterface.get_params(candidate, fingerprint, [], True, False)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    parser = CANParser(DBC[candidate]["pt"], [("FCA11", 0), ("SCC12", 0)], 0)

    _, sends = CI.apply(car.CarControl.new_message().as_reader(), 0)
    parser.update_strings([can_list_to_can_capnp(sends)])

    assert CP.openpilotLongitudinalControl
    assert {address for address, *_ in sends} & {0x38D, 0x483} == addresses
    assert (parser.vl["FCA11"]["FCA_Status"], parser.vl["SCC12"]["AEB_Status"]) == (fca11, not fca11)

  @pytest.mark.parametrize("braking", [False, True])
  def test_camera_scc_stock_aeb(self, braking):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x38D] = 8

    CP = CarInterface.get_params(CAR.HYUNDAI_KONA_EV_2022, fingerprint, [], True, False)
    CI = CarInterface(CP, CarController, CarState)

    fca_message = CANPacker(DBC[CP.carFingerprint]["pt"]).make_can_msg("FCA11", 2, {"CF_VSM_Warn": 2, "FCA_CmdAct": braking})
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([fca_message])])

    assert CS.stockAeb == braking
    assert CS.stockFcw != braking

  @pytest.mark.parametrize("candidate", [CAR.HYUNDAI_KONA_EV, CAR.HYUNDAI_KONA_EV_2022])
  def test_can_messages(self, mocker, candidate):
    disable_ecu = mocker.patch("openpilot.selfdrive.car.hyundai.interface.disable_ecu")

    fingerprint = gen_empty_fingerprint()
    fingerprint[2] = {0x38D: 8, 0x485: 4}

    CP = CarInterface.get_params(candidate, fingerprint, [], True, False)
    CarInterface.init(CP, None, None)

    # The camera keeps its own emergency braking messages, and there's no radar to disable
    messages = {(0x340, 0): 100, (0x389, 0): 50, (0x420, 0): 50, (0x421, 0): 50, (0x485, 0): 20, (0x4A2, 0): 2, (0x50A, 0): 5}
    if candidate not in CAMERA_SCC_CAR:
      messages |= {(0x38D, 0): 50, (0x483, 0): 5, (0x7D0, 0): 1}

    assert self.messages_sent(CP) == messages
    assert disable_ecu.called == (candidate not in CAMERA_SCC_CAR)

  @pytest.mark.parametrize("candidate", [CAR.HYUNDAI_TUCSON_4TH_GEN, CAR.KIA_SORENTO_4TH_GEN])
  def test_canfd_messages(self, mocker, candidate):
    disable_ecu = mocker.patch("openpilot.selfdrive.car.hyundai.interface.disable_ecu")

    # a comma 3 with the CAN FD kit has the car's buses 4 higher
    fingerprint = gen_empty_fingerprint()
    fingerprint[4][0x1CF] = 8

    CP = CarInterface.get_params(candidate, fingerprint, [], True, False)
    CarInterface.init(CP, None, None)

    messages = {(0x12A, 4): 100, (0x1A0, 4): 50, (0x1E0, 4): 20}
    if candidate in CANFD_RADAR_SCC_CAR:
      messages |= {(0x160, 4): 50, (0x7D0, 4): 1}

    assert self.messages_sent(CP) == messages
    assert [(call.kwargs["addr"], call.kwargs["bus"]) for call in disable_ecu.mock_calls] == [message for message in messages if message[0] == 0x7D0]

  @pytest.mark.parametrize("idx", range(16))
  @pytest.mark.parametrize("candidate", [CAR.HYUNDAI_IONIQ_HEV_2022, CAR.HYUNDAI_SONATA])
  def test_fca11_counter_and_checksum(self, candidate, idx):
    CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], True, False)
    commands = create_acc_commands(CANPacker(DBC[candidate]["pt"]), True, 0., 1., idx, car.CarControl.HUDControl.new_message(), 50, False, False, True, CP)
    dat = next(dat for address, _, dat, _ in commands if address == 0x38D)

    if candidate == CAR.HYUNDAI_IONIQ_HEV_2022:
      assert (dat[4], dat[7] & 0xF) == (0, idx % 15)
      assert sum(int(digit, 16) for digit in dat.hex()) % 16 == 0
    else:
      assert (dat[4] >> 3) & 0xF == idx % 15
      assert dat[7] == hyundai_checksum(dat[:7])

  @pytest.mark.parametrize("candidate", [CAR.GENESIS_G70_2026, CAR.GENESIS_G80_2ND_GEN, CAR.HYUNDAI_ELANTRA_2024, CAR.HYUNDAI_ELANTRA_HEV_2024,
                                         CAR.HYUNDAI_SONATA_LF_HYBRID, CAR.HYUNDAI_TUCSON_4TH_GEN_US, CAR.KIA_CEED_PHEV, CAR.KIA_CEED_SPORTSWAGON,
                                         CAR.KIA_K7_2017, CAR.KIA_NIRO_PLUS_EV, CAR.KIA_SELTOS_2023])
  def test_held_out(self, candidate):
    assert not CarInterface.get_params(candidate, gen_empty_fingerprint(), [], True, False).openpilotLongitudinalControl

  def test_radar_scc_hda2(self):
    CP = CarInterface.get_params(CAR.KIA_SORENTO_4TH_GEN, gen_empty_fingerprint(), [car.CarParams.CarFw(ecu=Ecu.adas)], True, False)

    assert not CP.openpilotLongitudinalControl


class TestHyundaiRelease:
  def records(self, mocker, candidate, ecu, version, release, source=FingerprintSource.fw, messages=None):
    fingerprint = gen_empty_fingerprint() | {0: messages or {}}
    car_fw = [car.CarParams.CarFw(ecu=ecu, fwVersion=version)]
    mocker.patch.object(car_helpers, "fingerprint", return_value=(candidate, fingerprint, "", car_fw, source, True))
    Params().put_bool("IsReleaseBranch", release)

    return car_helpers.get_car(None, None, False)[1].dashcamOnly

  @pytest.mark.parametrize("camera, by_messages, held", [
    (b"\xf1\x00OSE LKAS AT EUR LHD 1.00 1.09 95740-K4300 W50", None, True),
    (b"\xf1\x00OSE LKAS AT EUR LHD 1.00 1.09 95740-K4300 W50", CAR.HYUNDAI_KONA_EV, False),
    (b"\xf1\x00OSE LKAS AT EUR LHD 1.00 1.09 95740-K4300 W50", CAR.HYUNDAI_SONATA, True),  # the messages name another car
    (b"\xf1\x00OSE LKAS AT USA LHD 1.00 1.00 95740-K4300 W50", None, False),  # listed
  ])
  def test_camera_code(self, mocker, camera, by_messages, held):
    fw = {ecu: versions[0] for ecu, versions in FW_VERSIONS[CAR.HYUNDAI_KONA_EV].items()} | {(Ecu.fwdCamera, 0x7c4, None): camera}
    car_fw = [{"ecu": ecu[0], "address": ecu[1], "fwVersion": version, "brand": "hyundai"} for ecu, version in fw.items()]
    params = Params()
    params.put("CarParamsCache", car.CarParams.new_message(carFw=car_fw, carVin="1" * 17).to_bytes())

    mocker.patch.object(car_helpers, "can_fingerprint", return_value=(by_messages, gen_empty_fingerprint()))
    mocker.patch.object(car_helpers.messaging, "drain_sock_raw")

    for release in (False, True):
      params.put_bool("IsReleaseBranch", release)

      _, CP = car_helpers.get_car(None, None, False)

      assert CP.carFingerprint == CAR.HYUNDAI_KONA_EV
      assert CP.dashcamOnly == (held and release)

  @pytest.mark.parametrize("candidate", [CAR.GENESIS_G80, CAR.HYUNDAI_IONIQ_HEV_2022])
  def test_longitudinal_held_on_release(self, candidate):
    for release in (False, True):
      Params().put_bool("IsReleaseBranch", release)

      CP = CarInterface.get_params(candidate, gen_empty_fingerprint(), [], True, False)

      assert not CP.dashcamOnly
      assert CP.experimentalLongitudinalAvailable == CP.openpilotLongitudinalControl == (not release)

  @parameterized.expand([(CAR.GENESIS_G70_2026,), (CAR.GENESIS_G80_2ND_GEN,), (CAR.HYUNDAI_ELANTRA_2024,), (CAR.HYUNDAI_ELANTRA_HEV_2024,),
                         (CAR.HYUNDAI_KONA_2ND_GEN,), (CAR.HYUNDAI_KONA_HEV_2ND_GEN,), (CAR.HYUNDAI_PALISADE_2023,), (CAR.HYUNDAI_SANTA_CRUZ_2025,),
                         (CAR.HYUNDAI_SONATA_2024,), (CAR.HYUNDAI_SONATA_HEV_2024,), (CAR.HYUNDAI_SONATA_LF_HYBRID,), (CAR.HYUNDAI_TUCSON_2025,),
                         (CAR.HYUNDAI_TUCSON_4TH_GEN_US,), (CAR.HYUNDAI_TUCSON_HEV_2025,), (CAR.HYUNDAI_TUCSON_PHEV_2025,), (CAR.KIA_CARNIVAL_2025,),
                         (CAR.KIA_CEED_SPORTSWAGON,), (CAR.KIA_K4_2025,), (CAR.KIA_K5_2025,), (CAR.KIA_K5_HEV_2024,), (CAR.KIA_NIRO_PLUS_EV,),
                         (CAR.KIA_SELTOS_2023,), (CAR.KIA_SORENTO_2024,)])
  def test_records(self, candidate):
    for release in (False, True):
      Params().put_bool("IsReleaseBranch", release)

      assert CarInterface.get_params(candidate, gen_empty_fingerprint(), [], False, False).dashcamOnly == release

  @pytest.mark.parametrize("candidate, camera", [
    (CAR.GENESIS_GV70_ELECTRIFIED_1ST_GEN, b"\xf1\x00JK1EMFC  AT AUS RHD 1.00 1.01 99211-DS100 231101"),
    (CAR.HYUNDAI_KONA_EV_2ND_GEN, b"\xf1\x00SX2EMFC  AT KOR LHD 1.00 1.00 99211-BF000 231101"),
  ])
  def test_untested_camera_dates(self, mocker, candidate, camera):
    # not listed, but the date is between two that are
    for release in (False, True):
      assert self.records(mocker, candidate, Ecu.fwdCamera, camera, release) == release

  @pytest.mark.parametrize("candidate, ecu, tested, untested", [
    (CAR.GENESIS_GV70_1ST_GEN, (Ecu.fwdCamera, 0x7c4, None),
     b"\xf1\x00JK1 MFC  AT CAN LHD 1.00 1.04 99211-AR100 210204", b"\xf1\x00JK1 MFC  AT USA LHD 1.00 1.04 99211-AR100 210204"),
    (CAR.GENESIS_GV70_ELECTRIFIED_1ST_GEN, (Ecu.fwdCamera, 0x7c4, None),
     b"\xf1\x00JK1EMFC  AT USA LHD 1.00 1.00 99211-IT100 220919", b"\xf1\x00JK1EMFC  AT USA LHD 1.00 1.02 99211-IT100 240123"),
    (CAR.GENESIS_GV70_ELECTRIFIED_1ST_GEN, (Ecu.fwdRadar, 0x7d0, None),
     b"\xf1\x00JKev SCC -----      1.00 1.01 99110-DS000         ", b"\xf1\x00JKev SCC -----      1.00 1.00 99110-DS100         "),
    (CAR.GENESIS_GV80, (Ecu.fwdCamera, 0x7c4, None),
     b"\xf1\x00JX1 MFC  AT USA LHD 1.00 1.02 99211-T6110 220513", b"\xf1\x00JX1 MFC  AT USA LHD 1.00 1.06 99211-T6010 210208"),
    (CAR.GENESIS_GV80, (Ecu.fwdRadar, 0x7d0, None),
     b"\xf1\x00JX1_ SCC FHCUP      1.00 1.01 99110-T6100         ", b"\xf1\x00JX1_ SCC -----      1.00 1.03 99110-T6000         "),
    (CAR.HYUNDAI_KONA_EV_2ND_GEN, (Ecu.fwdCamera, 0x7c4, None),
     b"\xf1\x00SX2EMFC  AT KOR LHD 1.00 1.00 99211-BF000 230410", b"\xf1\x00SX2EMFC  AT EUR RHD 1.00 1.01 99211-BF101 250117"),
    (CAR.HYUNDAI_KONA_EV_2ND_GEN, (Ecu.fwdCamera, 0x7c4, None),
     b"\xf1\x00SX2EMFC  AT KOR LHD 1.00 1.00 99211-BF000 230410", b"\xf1\x00SX2EMFC  AT USA LHD 1.00 1.02 99211-BF000 230823"),
    (CAR.HYUNDAI_SANTA_FE, (Ecu.eps, 0x7d4, None),
     b"\xf1\x00TM  MDPS R 1.00 1.02 57700-S1100 4TMDP102", b"\xf1\x00TM  MDPS R 1.00 1.02 57700-S1190 4TMDP102"),
    (CAR.HYUNDAI_SANTA_FE, (Ecu.fwdRadar, 0x7d0, None),
     b"\xf1\x00TM__ SCC F-CUP      1.00 1.00 99110-S1210         ", b"\xf1\x00TM__ SCC F-CUP      1.00 1.00 99110-S1200         "),
    (CAR.HYUNDAI_STARIA_4TH_GEN, (Ecu.fwdCamera, 0x7c4, None),
     b"\xf1\x00US4 MFC  AT KOR LHD 1.00 1.06 99211-CG000 230524", b"\xf1\x00US4 MFC  AT EUR LHD 1.00 1.04 99211-CG000 210819"),
  ])
  def test_untested_parts(self, mocker, candidate, ecu, tested, untested):
    for version in (tested, untested):
      assert version in FW_VERSIONS[candidate][ecu]

      for release in (False, True):
        assert self.records(mocker, candidate, ecu[0], version, release) == (release and version == untested)

    # picked by hand
    assert not self.records(mocker, candidate, ecu[0], untested, True, FingerprintSource.fixed)

  def test_untested_parts_known_messages(self, mocker):
    # a release steers these without the new versions
    radar = b"\xf1\x00TM__ SCC F-CUP      1.00 1.00 99110-S1200         "
    assert not self.records(mocker, CAR.HYUNDAI_SANTA_FE, Ecu.fwdRadar, radar, True, messages=FINGERPRINTS[CAR.HYUNDAI_SANTA_FE][0])


class TestHyundaiSteering:
  def test_canfd_alternate_limits_2(self):
    CP = CarInterface.get_params(CAR.HYUNDAI_TUCSON_4TH_GEN_US, gen_empty_fingerprint(), [], False, False)
    CI = CarInterface(CP, CarController, CarState)
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("LFA", 0)], CanBus(CP).ECAN)

    CC = car.CarControl.new_message(latActive=True)
    CI.update(CC, [])

    # full torque and back, one frame at a time
    torques = []
    for frame in range(285):
      CC.actuators.steer = float(frame < 200)
      _, sends = CI.apply(CC.as_reader(), 0)
      parser.update_strings([can_list_to_can_capnp(sends)])
      torques.append(parser.vl["LFA"]["TORQUE_REQUEST"])

    assert CP.safetyConfigs[-1].safetyParam & Panda.FLAG_HYUNDAI_ALT_LIMITS_2
    assert torques == [*range(1, 171), *[170] * 30, *range(168, -1, -2)]


class TestHyundaiCanfdBlindspots:
  @pytest.mark.parametrize("candidate, frame, expected", [(CAR.HYUNDAI_IONIQ_5, "a0e3110312005a0a32000000020000000000000000000000", (False, True)),
                                                          (CAR.HYUNDAI_IONIQ_6, "1d9021830400008803000000000000000200000000000000", (True, False))])
  def test_logged(self, candidate, frame, expected):
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][0x1BA] = 24

    CI = CarInterface(CarInterface.get_params(candidate, fingerprint, [], False, False), CarController, CarState)
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp([[0x1BA, 0, bytes.fromhex(frame), 0]])])

    assert (CS.leftBlindspot, CS.rightBlindspot) == expected
