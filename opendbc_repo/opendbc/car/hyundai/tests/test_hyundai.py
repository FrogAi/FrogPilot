import math
import unittest
from unittest.mock import Mock, patch

from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, car_helpers, gen_empty_fingerprint
from opendbc.car.can_definitions import CanData
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.structs import CarControl, CarParams
from opendbc.car.fw_versions import build_fw_dict
from opendbc.car.hyundai.carcontroller import CANCEL_BUTTON_DELAY_FRAMES, get_safety_CP
from opendbc.car.hyundai.hyundaican import create_acc_commands, hyundai_checksum
from opendbc.car.hyundai.interface import CarInterface
from opendbc.car.hyundai.hyundaicanfd import CanBus
from opendbc.car.hyundai.radar_interface import RADAR_START_ADDR
from opendbc.car.hyundai.values import CAR, CCNC_CAR, TACO_TORQUE_HACK_CARS, Buttons, CarControllerParams, DBC, DATE_FW_ECUS, CANFD_FUZZY_WHITELIST, \
                                         PLATFORM_CODE_ECUS, HYUNDAI_VERSION_REQUEST_LONG, \
                                         HyundaiFlags, get_platform_codes, HyundaiSafetyFlags, match_fw_to_car_fuzzy
from opendbc.car.hyundai.fingerprints import FW_VERSIONS
from opendbc.car.lateral import get_max_angle_vm
from opendbc.car.vehicle_model import VehicleModel
from opendbc.testing import fuzzy_test, parameterized

Ecu = CarParams.Ecu

CANFD_EXPECTED_ECUS = {Ecu.fwdCamera, Ecu.fwdRadar}

# CAN-only feature flags that should not appear on CAN FD platforms
CAN_FEATURE_FLAGS = (HyundaiFlags.CLUSTER_GEARS | HyundaiFlags.TCU_GEARS | HyundaiFlags.CHECKSUM_CRC8 |
                     HyundaiFlags.CHECKSUM_6B | HyundaiFlags.LEGACY | HyundaiFlags.UNSUPPORTED_LONGITUDINAL |
                     HyundaiFlags.CAMERA_SCC)


def cars_with(flags):
  return {c for c in CAR if c.config.flags & flags}


class TestHyundaiAngleSteering(unittest.TestCase):
  def setUp(self):
    self._init_car(CAR.GENESIS_GV80_2025, lkas_alt=True)

  def _init_car(self, car_model, lkas_alt):
    # with HDA II the command goes to the ADAS ECU, and without it to the MDPS, both on bus 0
    fingerprint = gen_empty_fingerprint()
    self.pt_bus, self.steer_msg, self.active_signal = 0, "LFA_ALT", "ADAS_ActvACILvl2Sta"
    if lkas_alt:
      fingerprint[2][0x110] = 32
      self.pt_bus, self.steer_msg, self.active_signal = 1, "LKAS_ALT", "LKAS_ANGLE_ACTIVE"
    CP = CarInterface.get_params(car_model, fingerprint, [], False, False, False)
    self.CI = CarInterface(CP)
    self.CI.update([])
    self.packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
    self.parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [(self.steer_msg, 0)], 0)

  def _update(self, angle=0., torque=0, speed=20., mdps=None, other=()):
    wheel_speeds = {f"WHL_Spd{pos}Val": speed * CV.MS_TO_KPH for pos in ("FL", "FR", "RL", "RR")}
    msgs = [("WHEEL_SPEEDS", wheel_speeds), ("MDPS", {"MDPS_EstStrAnglVal": angle, "MDPS_StrTqSnsrVal": torque, **(mdps or {})}), *other]
    return self.CI.update([(1, [CanData(*self.packer.make_can_msg(msg, self.pt_bus, values)) for msg, values in msgs])])

  def _steer(self, angle, lat_active=True):
    CC = CarControl(enabled=True, latActive=lat_active)
    CC.actuators.steeringAngleDeg = angle
    actuators, sendcan = self.CI.apply(CC.as_reader(), 1)
    self.parser.update([(1, sendcan)])
    cmd = self.parser.vl[self.steer_msg]
    self.assertAlmostEqual(actuators.steeringAngleDeg, cmd["ADAS_StrAnglReqVal"], delta=0.051)
    return cmd[self.active_signal] == 2, cmd["ADAS_StrAnglReqVal"], cmd["ADAS_ACIAnglTqRedcGainVal"]

  def test_params(self):
    for car_model in CAR:
      angle = bool(car_model.config.flags & HyundaiFlags.CANFD_ANGLE_STEERING)
      for lkas_alt in (True, False):
        fingerprint = gen_empty_fingerprint()
        if lkas_alt:
          fingerprint[2][0x110] = 32
        CP = CarInterface.get_params(car_model, fingerprint, [CarParams.CarFw(ecu=Ecu.adas)], True, False, False)
        assert (CP.steerControlType == CarParams.SteerControlType.angle) == angle
        assert bool(CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.CANFD_ANGLE_STEERING) == angle
        if angle:
          # with stock longitudinal only, and only on the cars with the alternative LKA steering message, or with ccNC and LFA steering
          assert not CP.alphaLongitudinalAvailable and not CP.openpilotLongitudinalControl
          ccnc = bool(CP.flags & HyundaiFlags.CCNC)
          assert not (ccnc and lkas_alt)
          assert CP.dashcamOnly != (ccnc or lkas_alt)

      # which the car docs don't tell
      assert not (angle and CarInterface.get_params(car_model, gen_empty_fingerprint(), [], False, False, True).dashcamOnly)

  def test_release_without_hda2(self):
    # the Santa Fe is steered without HDA II too, and waits the same way
    for car_model in (CAR.HYUNDAI_SANTA_FE_5TH_GEN, CAR.HYUNDAI_SANTA_FE_HEV_5TH_GEN):
      assert CarInterface.get_params(car_model, gen_empty_fingerprint(), [], False, True, False).dashcamOnly

  def test_lateral_accel_limit(self):
    # safety limits them all as one car, which has to be the one that turns the most at the same angle
    VM = VehicleModel(get_safety_CP())
    cars = [CarInterface.get_non_essential_params(car_model) for car_model in cars_with(HyundaiFlags.CANFD_ANGLE_STEERING)]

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
    CS = self._update(angle=5., other=[("STEERING_SENSORS", {"STEERING_ANGLE": 6.5})])
    self.assertAlmostEqual(CS.steeringAngleDeg, 5., places=3)
    assert not CS.steerFaultTemporary and not CS.leftBlinker and not CS.rightBlinker

    for fault in ("MDPS_ADAS_AciFltSig_Lv2", "MDPS_LkaFailSta"):
      assert self._update(mdps={fault: 1}).steerFaultTemporary
      assert not self._update().steerFaultTemporary

    CS = self._update(other=[("BLINKERS", {"LEFT_LAMP_ALT": 1})])
    assert CS.leftBlinker and not CS.rightBlinker
    assert self._update(other=[("BLINKERS", {"RIGHT_LAMP_ALT": 1})]).rightBlinker

  def test_command(self):
    # while not steering, and once more after that, it's the wheel's angle with no torque
    self._update(angle=5.)
    for lat_active in (False, True):
      active, angle, gain = self._steer(8., lat_active)
      assert (active, round(angle, 1), gain) == (False, 5., 0)

    # then the wheel is turned to the wanted angle, with the torque easing in
    for _ in range(300):
      self._update(angle=angle)
      gain_last = gain
      active, angle, gain = self._steer(8.)
      assert active and gain_last - 0.005 < gain < gain_last + 0.005
    self.assertAlmostEqual(angle, 8., delta=0.051)
    assert gain > 0.8

    # which gives way to the driver, for as long as they turn against it
    for torque, low, high in ((800, 0.1, 0.35), (0, 0.8, 1)):
      for _ in range(300):
        self._update(angle=angle, torque=torque)
        active, _, gain = self._steer(8.)
        assert active
      assert low < gain < high

    # and stops at once
    assert self._steer(8., lat_active=False)[::2] == (False, 0)

  def test_command_lfa_alt(self):
    self._init_car(CAR.HYUNDAI_SANTA_FE_HEV_5TH_GEN, lkas_alt=False)
    self.test_command()

    # no ADAS ECU caps the angle, so the command never holds more than one would send, here at a speed where more is allowed
    angle = 0.
    for _ in range(200):
      self._update(angle=angle, speed=5.)
      active, angle, _ = self._steer(1000.)
    self.assertAlmostEqual(angle, 119.9, places=3)
    assert active

    self._update(angle=300., speed=5.)
    active, angle, _ = self._steer(0., lat_active=False)
    self.assertAlmostEqual(angle, 119.9, places=3)
    assert not active

  def test_waits_for_the_driver(self):
    # engaging while the driver steers, it waits for the wheel to be let go
    for lat_active in (False, True):
      for _ in range(10):
        self._update(angle=5., torque=400)
        assert not self._steer(0., lat_active)[0]

    # and to be back inside the lateral accel limit, which is 23 degrees at this speed
    for _ in range(20):
      self._update(angle=30.)
      assert not self._steer(0.)[0]

    for steering in (False, True, True):
      self._update(angle=20.)
      assert self._steer(0.)[0] == steering


class TestHyundaiFingerprint(unittest.TestCase):
  def _dashcam_only(self, car_model, car_fw, is_release, exact_match=True, source=CarParams.FingerprintSource.fw):
    match = (car_model, gen_empty_fingerprint(), "", car_fw, source, exact_match)
    with patch.object(car_helpers, "fingerprint", return_value=match):
      return car_helpers.get_car(Mock(), Mock(), Mock(), False, is_release).CP.dashcamOnly

  def test_feature_detection(self):
    # LKA steering
    for lka_steering in (True, False):
      fingerprint = gen_empty_fingerprint()
      if lka_steering:
        cam_can = CanBus(None, fingerprint).CAM
        fingerprint[cam_can] = [0x50, 0x110]  # LKA steering messages
      CP = CarInterface.get_params(CAR.KIA_EV6, fingerprint, [], False, False, False)
      assert bool(CP.flags & HyundaiFlags.CANFD_LKA_STEER_MSG) == lka_steering

    # radar available
    for radar in (True, False):
      fingerprint = gen_empty_fingerprint()
      if radar:
        fingerprint[1][RADAR_START_ADDR] = 8
      CP = CarInterface.get_params(CAR.HYUNDAI_SONATA, fingerprint, [], False, False, False)
      assert CP.radarUnavailable != radar

  def test_ccnc(self):
    # ccNC is handled with LFA steering (without HDA II), with stock longitudinal only
    for car_model in CAR:
      CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], True, False, False)
      ccnc = car_model in CCNC_CAR
      assert bool(CP.flags & HyundaiFlags.CCNC) == ccnc
      assert bool(CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.CANFD_CCNC) == ccnc
      assert not (ccnc and (CP.openpilotLongitudinalControl or CP.dashcamOnly))

    # with HDA II (LKA steering) only the Kona Electric, the 2025 Carnival, and the cars steered by angle are supported
    for car_model in CCNC_CAR - set(TACO_TORQUE_HACK_CARS.values()):
      for lka_msg in (0x50, 0x110):
        fingerprint = gen_empty_fingerprint()
        fingerprint[CanBus(None, fingerprint).CAM][lka_msg] = 32
        CP = CarInterface.get_params(car_model, fingerprint, [CarParams.CarFw(ecu=Ecu.adas)], True, False, False)
        angle = car_model.config.flags & HyundaiFlags.CANFD_ANGLE_STEERING
        assert CP.dashcamOnly != (lka_msg == 0x110 if angle else car_model in (CAR.HYUNDAI_KONA_EV_2ND_GEN, CAR.KIA_CARNIVAL_2025))
        assert not CP.alphaLongitudinalAvailable
        assert not CP.flags & HyundaiFlags.CCNC
        assert not CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.CANFD_CCNC

  def test_ccnc_blinkers(self):
    for car_model in CCNC_CAR:
      for lka_steering in (True, False):
        fingerprint = gen_empty_fingerprint()
        if lka_steering:
          fingerprint[CanBus(None, fingerprint).CAM][0x50] = 16
        CP = CarInterface.get_params(car_model, fingerprint, [], False, False, False)
        CI = CarInterface(CP)
        CI.update([])

        packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
        CS = CI.update([(1, [CanData(*packer.make_can_msg("BLINKERS", CanBus(CP).ECAN, {"LEFT_LAMP_ALT": 1}))])])
        assert CS.leftBlinker and not CS.rightBlinker, car_model

  @parameterized("car_model, steer_addr, mdps_status", [(CAR.HYUNDAI_SANTA_FE_5TH_GEN, 0xCB, (1, 1, 0)), (CAR.KIA_CARNIVAL_2025, 0x12A, (2, 0, 1))])
  def test_ccnc_messages(self, car_model, steer_addr, mdps_status):
    CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], False, False, False)
    CAN = CanBus(CP)
    CI = CarInterface(CP)
    CI.update([])
    packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
    parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("CCNC_0x161", 0), ("CCNC_0x162", 0)], CAN.ECAN)
    parser_cam = CANParser(DBC[CP.carFingerprint][Bus.pt], [("MDPS", 0)], CAN.CAM)
    warning_sigs = {msg: {sig: 1 for sig in parser.vl[msg] if sig.startswith(("ALERTS_", "DAW_ICON", "FAULT_", "SOUNDS_"))}
                    for msg in ("CCNC_0x161", "CCNC_0x162")}

    for frame in range(10):
      # the camera sends its HUD at 20 Hz, here with a count skipped
      first, counter = frame < 5, 7 if frame < 5 else 9
      msgs = [packer.make_can_msg("MDPS", CAN.ECAN, {"COUNTER": 42, "MDPS_LkaToiActvSta": 1, "MDPS_StrTqSnsrVal": 120,
                                                     "MDPS_ADASAciActvSta_Lv2": 2})]
      if frame % 5 == 0:
        msgs += [packer.make_can_msg("CCNC_0x161", CAN.CAM, {"COUNTER": counter, "SETSPEED_SPEED": 45} | warning_sigs["CCNC_0x161"]),
                 packer.make_can_msg("CCNC_0x162", CAN.CAM, {"COUNTER": counter, "SPEEDLIMIT": 40} | warning_sigs["CCNC_0x162"])]
      CI.update([(1, [CanData(*msg) for msg in msgs])])
      _, sendcan = CI.apply(CarControl(latActive=first).as_reader(), 1)
      parser.update([(1, sendcan)])
      parser_cam.update([(1, sendcan)])

      # the camera gets the MDPS status with the interface openpilot steers by idle, counted on its own
      mdps = parser_cam.vl["MDPS"]
      assert (mdps["MDPS_ADASAciActvSta_Lv2"], mdps["MDPS_LkaToiActvSta"], mdps["MDPS_LkaToiUnblSta"]) == mdps_status
      assert (mdps["COUNTER"], mdps["MDPS_StrTqSnsrVal"]) == (frame, 120)

      # the HUD is sent at the camera's rate, in place of LFAHDA_CLUSTER
      addrs = {addr for addr, _, bus in sendcan if bus == CAN.ECAN}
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
      CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], True, False, False)
      blended = car_model == CAR.HYUNDAI_PALISADE_2023
      assert bool(CP.flags & HyundaiFlags.CAN_CANFD_BLENDED) == blended
      assert bool(CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.CAN_CANFD_BLENDED) == blended
      assert not (blended and (CP.openpilotLongitudinalControl or CP.dashcamOnly))

    # with HDA II (LKA steering), the car's messages are on bus 1
    for lka_steering, pt_bus in ((False, 0), (True, 1)):
      fingerprint = gen_empty_fingerprint()
      fingerprint[pt_bus].update({0x391: 8, 0x58b: 8})
      if lka_steering:
        fingerprint[2][0x50] = 16
      CP = CarInterface.get_params(CAR.HYUNDAI_PALISADE_2023, fingerprint, [], True, False, False)
      assert bool(CP.flags & HyundaiFlags.CANFD_LKA_STEER_MSG) == lka_steering
      assert bool(CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.CANFD_LKA_STEER_MSG) == lka_steering
      assert CP.flags & HyundaiFlags.HAS_BSM and CP.flags & HyundaiFlags.HAS_LDA_BUTTON
      assert not (CP.openpilotLongitudinalControl or CP.dashcamOnly)

    # the alternative LKA steering message is not supported yet
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x110] = 32
    assert CarInterface.get_params(CAR.HYUNDAI_PALISADE_2023, fingerprint, [], True, False, False).dashcamOnly

  def test_can_canfd_blended_messages(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x485] = 8
    CP = CarInterface.get_params(CAR.HYUNDAI_PALISADE_2023, fingerprint, [], False, False, False)
    CI = CarInterface(CP)
    CI.update([])
    packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
    parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("LKAS11", 0), ("LFAHDA_MFC", 0)], 0)

    CC = CarControl(enabled=True, latActive=True)
    CC.actuators.torque = 1.
    for frame in range(20):
      scc12 = packer.make_can_msg("SCC12", 0, {"MainMode_ACC": 1, "ACCMode": 1, "VSetDis": 45})
      CS = CI.update([(1, [CanData(*scc12)])])
      assert CS.cruiseState.available and CS.cruiseState.enabled
      self.assertAlmostEqual(CS.cruiseState.speed * CV.MS_TO_KPH, 45, places=3)

      _, sendcan = CI.apply(CC.as_reader(), 1)
      assert {(addr, len(dat), bus) for addr, dat, bus in sendcan} == ({(0x340, 8, 0), (0x485, 8, 0)} if frame % 5 == 0 else {(0x340, 8, 0)})
      parser.update([(1, sendcan)])
      lkas11, lfahda = parser.vl["LKAS11"], parser.vl["LFAHDA_MFC"]
      assert (lkas11["CR_Lkas_StrToqReq"], lkas11["CF_Lkas_ActToi"], lkas11["CF_Lkas_MsgCount"]) == (2 * (frame + 1), 1, frame % 15)
      assert (lfahda["LFA_Icon_State"], lfahda["COUNTER"]) == (2, frame // 5)

  def test_can_canfd_blended_lka_steering_messages(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x50] = 16
    CP = CarInterface.get_params(CAR.HYUNDAI_PALISADE_2023, fingerprint, [], False, False, False)
    CI = CarInterface(CP)
    CI.update([])
    packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
    parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("LKAS", 0), ("CAM_0x2a4", 0)], 0)
    parser_pt = CANParser(DBC[CP.carFingerprint][Bus.pt], [("CLU11", 0)], 1)

    CC = CarControl(enabled=True, latActive=True)
    CC.actuators.torque = 1.
    for frame in range(20):
      scc12 = packer.make_can_msg("SCC12", 1, {"MainMode_ACC": 1, "ACCMode": 1, "VSetDis": 45})
      cam = packer.make_can_msg("CAM_0x2a4", 2, {"COUNTER": 100 + frame, "LEFT_LANE_LINE": 1, "RIGHT_LANE_LINE": 1, "BYTE20": 7})
      CS = CI.update([(1, [CanData(*scc12), CanData(*cam)])])
      assert CS.cruiseState.available and CS.cruiseState.enabled

      _, sendcan = CI.apply(CC.as_reader(), 1)
      assert {(addr, len(dat), bus) for addr, dat, bus in sendcan} == ({(0x50, 16, 0), (0x2A4, 24, 0)} if frame % 5 == 0 else {(0x50, 16, 0)})
      parser.update([(1, sendcan)])
      lkas, suppress_lfa = parser.vl["LKAS"], parser.vl["CAM_0x2a4"]
      assert (lkas["StrTqReqVal"], lkas["ActToiSta"], lkas["LKA_SysIndReq"], lkas["COUNTER"]) == (2 * (frame + 1), 1, 2, frame)
      # the ADAS ECU gets the camera's message without its lane lines
      if frame % 5 == 0:
        assert (suppress_lfa["COUNTER"], suppress_lfa["LEFT_LANE_LINE"], suppress_lfa["RIGHT_LANE_LINE"], suppress_lfa["BYTE20"]) == (100 + frame, 0, 0, 7)

    # buttons are sent on the car's bus
    CC.cruiseControl.cancel = True
    for _ in range(CANCEL_BUTTON_DELAY_FRAMES + 1):
      _, sendcan = CI.apply(CC.as_reader(), 1)
    assert (0x4F1, 4, 1) in {(addr, len(dat), bus) for addr, dat, bus in sendcan}
    parser_pt.update([(1, sendcan)])
    assert parser_pt.vl["CLU11"]["CF_Clu_CruiseSwState"] == Buttons.CANCEL

  def test_lka_steering_alt_buttons(self):
    # only the 2025 Carnival is known to lack CRUISE_BUTTONS, which can be quiet while fingerprinting on the others
    for car_model in cars_with(HyundaiFlags.CANFD):
      for lka_msg in (0x50, 0x110):
        for has_buttons in (True, False):
          fingerprint = gen_empty_fingerprint()
          fingerprint[2][lka_msg] = 32
          if has_buttons:
            fingerprint[1][0x1cf] = 8
          CP = CarInterface.get_params(car_model, fingerprint, [], False, False, False)
          alt_buttons = car_model == CAR.KIA_CARNIVAL_2025 and not has_buttons
          assert bool(CP.flags & HyundaiFlags.CANFD_ALT_BUTTONS) == alt_buttons
          assert bool(CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.CANFD_ALT_BUTTONS) == alt_buttons

  def test_lka_steering_alt_buttons_messages(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2][0x110] = 32
    CP = CarInterface.get_params(CAR.KIA_CARNIVAL_2025, fingerprint, [], False, False, False)
    packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])

    # the cancel button is a pause/resume toggle, so it waits for the car to cancel by itself
    for control, button, delay in (("cancel", Buttons.CANCEL, CANCEL_BUTTON_DELAY_FRAMES), ("resume", Buttons.RES_ACCEL, 0)):
      parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("CRUISE_BUTTONS_ALT", 0)], 1)
      car_values = {sig: 1 for sig in parser.vl["CRUISE_BUTTONS_ALT"] if sig != "CHECKSUM"} | {"COUNTER": 255, "CRUISE_BUTTONS": 0}
      CI = CarInterface(CP)
      CI.update([])
      CI.update([(1, [CanData(*packer.make_can_msg("CRUISE_BUTTONS_ALT", 1, car_values))])])
      for _ in range(30):
        CI.apply(CarControl().as_reader(), 1)

      CC = CarControl()
      setattr(CC.cruiseControl, control, True)
      for frame in range(delay + 1):
        _, sendcan = CI.apply(CC.as_reader(), 1)
        # not SCC_CONTROL (0x1A0) or CRUISE_BUTTONS (0x1CF)
        sent = {(addr, len(dat), bus) for addr, dat, bus in sendcan if addr in (0x1A0, 0x1AA, 0x1CF)}
        assert sent == ({(0x1AA, 16, 1)} if frame == delay else set())

      # everything but the button and the counter is as the car sent it
      parser.update([(1, sendcan)])
      sent_values = car_values | {"COUNTER": 0, "CRUISE_BUTTONS": button}
      assert {sig: parser.vl["CRUISE_BUTTONS_ALT"][sig] for sig in sent_values} == sent_values

  def test_carnival_2025_dashcam(self):
    # gas and hybrid, with and without HDA II (LKA steering)
    for hybrid in (True, False):
      for lka_steering in (True, False):
        fingerprint = gen_empty_fingerprint()
        if hybrid:
          fingerprint[1 if lka_steering else 0][0xFA] = 16
        if lka_steering:
          fingerprint[2][0x110] = 32
        for is_release in (True, False):
          CP = CarInterface.get_params(CAR.KIA_CARNIVAL_2025, fingerprint, [], False, is_release, False)
          assert CP.dashcamOnly == is_release

  def test_untested_parts(self):
    # only cars recognized by a new version are held back, and only on release branches
    for car_model, ecu, tested, untested in (
      (CAR.GENESIS_GV70_1ST_GEN, (Ecu.fwdCamera, 0x7c4, None),
       b'\xf1\x00JK1 MFC  AT CAN LHD 1.00 1.04 99211-AR100 210204', b'\xf1\x00JK1 MFC  AT USA LHD 1.00 1.04 99211-AR100 210204'),
      (CAR.GENESIS_GV70_ELECTRIFIED_1ST_GEN, (Ecu.fwdCamera, 0x7c4, None),
       b'\xf1\x00JK1EMFC  AT USA LHD 1.00 1.01 99211-IT100 230628', b'\xf1\x00JK1EMFC  AT USA LHD 1.00 1.02 99211-IT100 240123'),
      (CAR.GENESIS_GV70_ELECTRIFIED_1ST_GEN, (Ecu.fwdRadar, 0x7d0, None),
       b'\xf1\x00JKev SCC -----      1.00 1.01 99110-DS000         ', b'\xf1\x00JKev SCC -----      1.00 1.00 99110-DS100         '),
      (CAR.GENESIS_GV80, (Ecu.fwdCamera, 0x7c4, None),
       b'\xf1\x00JX1 MFC  AT USA LHD 1.00 1.02 99211-T6110 220513', b'\xf1\x00JX1 MFC  AT USA LHD 1.00 1.06 99211-T6010 210208'),
      (CAR.GENESIS_GV80, (Ecu.fwdRadar, 0x7d0, None),
       b'\xf1\x00JX1_ SCC FHCUP      1.00 1.01 99110-T6100         ', b'\xf1\x00JX1_ SCC -----      1.00 1.03 99110-T6000         '),
      (CAR.HYUNDAI_KONA_EV_2ND_GEN, (Ecu.fwdCamera, 0x7c4, None),
       b'\xf1\x00SX2EMFC  AT KOR LHD 1.00 1.00 99211-BF000 230410', b'\xf1\x00SX2EMFC  AT EUR RHD 1.00 1.01 99211-BF101 250117'),
      (CAR.HYUNDAI_KONA_EV_2ND_GEN, (Ecu.fwdCamera, 0x7c4, None),
       b'\xf1\x00SX2EMFC  AT KOR LHD 1.00 1.00 99211-BF000 230410', b'\xf1\x00SX2EMFC  AT USA LHD 1.00 1.02 99211-BF000 230823'),
      (CAR.HYUNDAI_SANTA_FE, (Ecu.eps, 0x7d4, None),
       b'\xf1\x00TM  MDPS R 1.00 1.02 57700-S1100 4TMDP102', b'\xf1\x00TM  MDPS R 1.00 1.02 57700-S1190 4TMDP102'),
      (CAR.HYUNDAI_SANTA_FE, (Ecu.fwdRadar, 0x7d0, None),
       b'\xf1\x00TM__ SCC F-CUP      1.00 1.00 99110-S1210         ', b'\xf1\x00TM__ SCC F-CUP      1.00 1.00 99110-S1200         '),
      (CAR.HYUNDAI_STARIA_4TH_GEN, (Ecu.fwdCamera, 0x7c4, None),
       b'\xf1\x00US4 MFC  AT KOR LHD 1.00 1.06 99211-CG000 230524', b'\xf1\x00US4 MFC  AT EUR LHD 1.00 1.04 99211-CG000 210819'),
    ):
      for fw in (tested, untested):
        assert fw in FW_VERSIONS[car_model][ecu]
        car_fw = [CarParams.CarFw(ecu=ecu[0], fwVersion=fw)]
        for is_release in (True, False):
          assert self._dashcam_only(car_model, car_fw, is_release) == (is_release and fw == untested)

        # picked by hand
        assert not self._dashcam_only(car_model, car_fw, is_release=True, source=CarParams.FingerprintSource.fixed)

  def test_untested_camera_dates(self):
    # not listed, but the date is between two that are
    for car_model, camera in (
      (CAR.GENESIS_GV70_ELECTRIFIED_1ST_GEN, b'\xf1\x00JK1EMFC  AT AUS RHD 1.00 1.01 99211-DS100 231101'),
      (CAR.HYUNDAI_KONA_EV_2ND_GEN, b'\xf1\x00SX2EMFC  AT KOR LHD 1.00 1.00 99211-BF000 231101'),
    ):
      for is_release in (True, False):
        assert self._dashcam_only(car_model, [CarParams.CarFw(ecu=Ecu.fwdCamera, fwVersion=camera)], is_release) == is_release

  def test_alternate_limits(self):
    # Alternate lateral control limits, for high torque cars, verify Panda safety mode flag is set
    fingerprint = gen_empty_fingerprint()
    for car_model in CAR:
      CP = CarInterface.get_params(car_model, fingerprint, [], False, False, False)
      assert bool(CP.flags & HyundaiFlags.ALT_LIMITS) == bool(CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.ALT_LIMITS)
      assert bool(CP.flags & HyundaiFlags.ALT_LIMITS_2) == bool(CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.ALT_LIMITS_2)

  def test_canfd_alternate_limits_2(self):
    # full torque and back, one frame at a time
    CP = CarInterface.get_params(CAR.HYUNDAI_TUCSON_4TH_GEN_US, gen_empty_fingerprint(), [], False, False, False)
    CI = CarInterface(CP)
    CI.update([])
    parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("LFA", 0)], CanBus(CP).ECAN)

    CC = CarControl(latActive=True)
    torques = []
    for frame in range(285):
      CC.actuators.torque = float(frame < 200)
      _, sendcan = CI.apply(CC.as_reader(), 1)
      parser.update([(1, sendcan)])
      torques.append(parser.vl["LFA"]["StrTqReqVal"])

    assert torques == [*range(1, 171), *[170] * 30, *range(168, -1, -2)]

  def test_niro_phev_2020_features(self):
    fingerprint = gen_empty_fingerprint()
    older = CarInterface.get_params(CAR.KIA_NIRO_PHEV, fingerprint, [], True, False, False)
    premium_2020 = CarInterface.get_params(CAR.KIA_NIRO_PHEV_2020, fingerprint, [], True, False, False)

    assert older.flags & HyundaiFlags.UNSUPPORTED_LONGITUDINAL
    assert older.flags & HyundaiFlags.MIN_STEER_32_MPH
    assert older.minSteerSpeed > 10.
    assert not older.alphaLongitudinalAvailable

    assert premium_2020.flags & HyundaiFlags.UNSUPPORTED_LONGITUDINAL
    assert not premium_2020.flags & HyundaiFlags.MIN_STEER_32_MPH
    assert premium_2020.minSteerSpeed == 0.
    assert not premium_2020.alphaLongitudinalAvailable
    assert not premium_2020.openpilotLongitudinalControl

    assert CarControllerParams(older).STEER_MAX == 255
    assert CarControllerParams(premium_2020).STEER_MAX == 255

  def test_stock_longitudinal_only(self):
    # openpilot longitudinal would turn off these cars' own emergency braking
    for car_model in (CAR.HYUNDAI_SONATA_LF_HYBRID, CAR.KIA_CEED_SPORTSWAGON, CAR.KIA_SELTOS_2023):
      CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], True, False, False)
      assert not CP.openpilotLongitudinalControl

  def test_longitudinal_held_on_release(self):
    for car_model in (CAR.GENESIS_G80, CAR.HYUNDAI_IONIQ_HEV_2022):
      for is_release in (True, False):
        CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], True, is_release, False)
        assert not CP.dashcamOnly
        assert CP.alphaLongitudinalAvailable == CP.openpilotLongitudinalControl == (not is_release)

  def test_aeb_disabled_status(self):
    # openpilot longitudinal turns off the radar and its emergency braking, so one message has to tell the car that AEB is disabled
    for car_model, fca11, expected_addrs in (
      (CAR.GENESIS_G80, False, set()),
      (CAR.GENESIS_G90, False, {0x483}),
      (CAR.HYUNDAI_IONIQ_HEV_2022, True, {0x38D, 0x483}),
      (CAR.HYUNDAI_SONATA, True, {0x38D, 0x483}),
    ):
      with self.subTest(car_model=car_model.value):
        fingerprint = gen_empty_fingerprint()
        if fca11:
          fingerprint[0][0x38D] = 8
        CP = CarInterface.get_params(car_model, fingerprint, [], True, False, False)
        assert CP.openpilotLongitudinalControl

        CI = CarInterface(CP)
        CI.update([])
        _, sendcan = CI.apply(CarControl().as_reader(), 1)
        parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("FCA11", 0), ("SCC12", 0)], 0)
        parser.update([(1, sendcan)])
        assert {addr for addr, _, _ in sendcan} & {0x38D, 0x483} == expected_addrs
        assert (parser.vl["FCA11"]["FCA_Status"], parser.vl["SCC12"]["AEB_Status"]) == (fca11, not fca11)

  def test_radar_tester_present(self):
    # the camera runs the 2022 car's cruise, so there is no radar to keep disabled
    for car_model, radar_disabled in ((CAR.HYUNDAI_KONA_EV, True), (CAR.HYUNDAI_KONA_EV_2022, False)):
      with self.subTest(car_model=car_model.value):
        CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], True, False, False)
        assert CP.openpilotLongitudinalControl

        CI = CarInterface(CP)
        CI.update([])
        _, sendcan = CI.apply(CarControl().as_reader(), 1)
        assert (0x7D0 in {addr for addr, _, _ in sendcan}) == radar_disabled

  def test_mdps12_copy(self):
    # the camera of a G90 with FCA11 gets the MDPS status with the torque interface idle, counted on its own, with stock longitudinal only
    for car_model, alpha_long, fca11, sent in ((CAR.GENESIS_G90, False, True, True), (CAR.GENESIS_G90, False, False, False),
                                               (CAR.GENESIS_G90, True, True, False), (CAR.GENESIS_G80, False, True, False)):
      with self.subTest(car_model=car_model.value, alpha_long=alpha_long, fca11=fca11):
        fingerprint = gen_empty_fingerprint()
        if fca11:
          fingerprint[0][0x38D] = 8

        CP = CarInterface.get_params(car_model, fingerprint, [], alpha_long, False, False)
        assert CP.openpilotLongitudinalControl == alpha_long
        assert bool(CP.safetyConfigs[-1].safetyParam & HyundaiSafetyFlags.SEND_MDPS12) == sent

        CI = CarInterface(CP)
        CI.update([])
        packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])
        parser = CANParser(DBC[CP.carFingerprint][Bus.pt], [("MDPS12", 0)], 0)
        parser_cam = CANParser(DBC[CP.carFingerprint][Bus.pt], [("MDPS12", 0)], 2)

        for frame in range(257):
          mdps12 = packer.make_can_msg("MDPS12", 0, {"CR_Mdps_StrColTq": frame, "CF_Mdps_Def": 1, "CF_Mdps_ToiActive": 1, "CF_Mdps_ToiFlt": 1,
                                                     "CF_Mdps_FailStat": 1, "CF_Mdps_MsgCount2": 42, "CF_Mdps_Chksum2": 7, "CF_Mdps_SErr": 1,
                                                     "CR_Mdps_StrTq": 1.5, "CR_Mdps_OutTq": 30})
          CI.update([(1, [CanData(*mdps12)])])
          _, sendcan = CI.apply(CarControl(latActive=frame % 2 == 0).as_reader(), 1)
          copies = [(bus, dat) for addr, dat, bus in sendcan if addr == 0x251]
          assert [bus for bus, _ in copies] == ([2] if sent else [])

          if sent:
            dat = copies[0][1]
            parser.update([(1, [mdps12])])
            parser_cam.update([(1, sendcan)])
            assert parser_cam.vl["MDPS12"] == parser.vl["MDPS12"] | {"CF_Mdps_ToiActive": 0, "CF_Mdps_ToiUnavail": 1, "CF_Mdps_MsgCount2": frame % 256,
                                                                     "CF_Mdps_Chksum2": sum(dat[:3] + dat[4:]) % 256}

  def test_fca11_counter_and_checksum(self):
    packer = CANPacker("hyundai_can_generated")
    for car_model in (CAR.HYUNDAI_IONIQ_HEV_2022, CAR.HYUNDAI_SONATA):
      CP = CarInterface.get_params(car_model, gen_empty_fingerprint(), [], True, False, False)
      for idx in range(16):
        with self.subTest(car_model=car_model.value, idx=idx):
          commands = create_acc_commands(packer, True, 0., 1., idx, CarControl.HUDControl(), 50, False, False, True, CP)
          dat = next(dat for addr, dat, _ in commands if addr == 0x38D)
          if car_model == CAR.HYUNDAI_IONIQ_HEV_2022:
            assert (dat[4], dat[7] & 0xF) == (0, idx % 15)
            assert sum(int(digit, 16) for digit in dat.hex()) % 16 == 0
          else:
            assert (dat[4] >> 3) & 0xF == idx % 15
            assert dat[7] == hyundai_checksum(dat[:7])

  def test_can_features(self):
    for car_model in CAR:
      flags = car_model.config.flags
      # Test no EV/HEV with cluster/TCU gears (should all use ELECT_GEAR)
      if flags & (HyundaiFlags.HYBRID | HyundaiFlags.EV):
        assert not (flags & (HyundaiFlags.CLUSTER_GEARS | HyundaiFlags.TCU_GEARS))

      # Test CAN FD car not in CAN feature lists
      if flags & HyundaiFlags.CANFD:
        assert not (flags & CAN_FEATURE_FLAGS), "CAN FD car unexpectedly has a CAN feature flag"

  def test_hybrid_ev_flags(self):
    for car_model in CAR:
      flags = car_model.config.flags
      assert not (flags & HyundaiFlags.HYBRID and flags & HyundaiFlags.EV), "Shared cars between hybrid and EV"
      assert not (flags & HyundaiFlags.CANFD and flags & HyundaiFlags.HYBRID), \
        "Hard coding CAN FD cars as hybrid is no longer supported"

  def test_canfd_ecu_whitelist(self):
    # Asserts only expected Ecus can exist in database for CAN-FD cars
    for car_model in CAR:
      if not (car_model.config.flags & HyundaiFlags.CANFD) or car_model in TACO_TORQUE_HACK_CARS.values():
        continue
      ecus = {fw[0] for fw in FW_VERSIONS[car_model].keys()}
      ecus_not_in_whitelist = ecus - CANFD_EXPECTED_ECUS
      ecu_strings = ", ".join([f"Ecu.{ecu}" for ecu in ecus_not_in_whitelist])
      assert len(ecus_not_in_whitelist) == 0, \
                       f"{car_model}: Car model has unexpected ECUs: {ecu_strings}"

  def test_blacklisted_parts(self):
    # Asserts no ECUs known to be shared across platforms exist in the database.
    # Tucson having Santa Cruz camera and EPS for example
    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
        if car_model in (CAR.HYUNDAI_SANTA_CRUZ_1ST_GEN, CAR.HYUNDAI_TUCSON_4TH_GEN_US):
          raise unittest.SkipTest("Skip checking Santa Cruz for its parts")

        for code, _ in get_platform_codes(ecus[(Ecu.fwdCamera, 0x7c4, None)]):
          if b"-" not in code:
            continue
          part = code.split(b"-")[1]
          assert not part.startswith(b'CW'), "Car has bad part number"

  def test_correct_ecu_response_database(self):
    """
    Assert standard responses for certain ECUs, since they can
    respond to multiple queries with different data
    """
    expected_fw_prefix = HYUNDAI_VERSION_REQUEST_LONG[1:]
    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
        for ecu, fws in ecus.items():
          assert all(fw.startswith(expected_fw_prefix) for fw in fws), \
                          f"FW from unexpected request in database: {(ecu, fws)}"

  @fuzzy_test(max_examples=100)
  def test_platform_codes_fuzzy_fw(self, fuzzy):
    """Ensure function doesn't raise an exception"""
    get_platform_codes(fuzzy.list(fuzzy.binary))

  def test_expected_platform_codes(self):
    # Ensures we don't accidentally add multiple platform codes for a car unless it is intentional
    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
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
  def test_platform_code_ecus_available(self):
    # TODO: add queries for these non-CAN FD cars to get EPS
    no_eps_platforms = cars_with(HyundaiFlags.CANFD) | {CAR.KIA_SORENTO, CAR.KIA_OPTIMA_G4, CAR.KIA_OPTIMA_G4_FL, CAR.KIA_OPTIMA_H, CAR.KIA_K7_2017,
                                    CAR.KIA_OPTIMA_H_G4_FL, CAR.HYUNDAI_SONATA_LF, CAR.HYUNDAI_TUCSON, CAR.GENESIS_G90, CAR.GENESIS_G80, CAR.HYUNDAI_ELANTRA,
                                    CAR.HYUNDAI_SONATA_LF_HYBRID}
    # Its EPS answers, but only one version is known, and the camera and radar already tell the car apart
    no_eps_platforms |= {CAR.GENESIS_G70_2026}

    # Asserts ECU keys essential for fuzzy fingerprinting are available on all platforms
    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
        for platform_code_ecu in PLATFORM_CODE_ECUS:
          if platform_code_ecu in (Ecu.fwdRadar, Ecu.eps) and car_model == CAR.HYUNDAI_GENESIS:
            continue
          if platform_code_ecu == Ecu.eps and car_model in no_eps_platforms:
            continue
          assert platform_code_ecu in [e[0] for e in ecus]

  def test_fw_format(self):
    # Asserts:
    # - every supported ECU FW version returns one platform code
    # - every supported ECU FW version has a part number
    # - expected parsing of ECU FW dates

    for car_model, ecus in FW_VERSIONS.items():
      with self.subTest(car_model=car_model.value):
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
            raise unittest.SkipTest("No part numbers for car model")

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
        matches = match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS)
        assert matches == ({car_model} if expected else set()), date

  def test_fuzzy_code_on_release(self):
    # an unlisted version with a three character code can be an unlisted model year, so it needs a drive first
    for car_model, camera, exact_match, held in (
      (CAR.HYUNDAI_ELANTRA_GT_I30, b"\xf1\x00PD  LKAS AT EUR LHD 1.00 1.09 95740-G3000 A52", False, True),
      (CAR.HYUNDAI_ELANTRA_GT_I30, b"\xf1\x00PD  LKAS AT EUR LHD 1.00 1.09 95740-G3000 A52", True, False),
      (CAR.HYUNDAI_SONATA, b"\xf1\x00DN8 MFC  AT EUR LHD 1.00 1.09 99211-L0000 200101", False, False),
    ):
      car_fw = [CarParams.CarFw(ecu=Ecu.fwdCamera, fwVersion=camera)]
      for is_release in (False, True):
        assert self._dashcam_only(car_model, car_fw, is_release, exact_match) == (held and is_release)

  def test_fuzzy_other_steering_computer(self):
    # 2022 Forte from Vietnam and 2024 Cerato from Australia, with the camera and radar parts of the listed Fortes and a steering computer of their own
    for camera, eps in (
      (b"\xf1\x00BDP LKAS AT KOR LHD 1.00 1.05 99211-M6500 744", b"\xf1\x00BD  MDPS C 1.00 1.02 56310M6610\x00 4BPDC102"),
      (b"\xf1\x00BDP LKAS AT AUS RHD 1.01 1.06 99211-M6500 745", b"\xf1\x00BD  MDPS C 1.00 1.02 56310M6880\x00 4BPDC102"),
    ):
      live_fw = {
        (0x7c4, None): {camera},
        (0x7d0, None): {b"\xf1\x00BDPE_SCC F-CUPC     1.01 1.04 99110-M6500\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
        (0x7d4, None): {eps},
      }
      assert CAR.KIA_FORTE not in match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS)

      # with a listed Forte's steering computer, it's a Forte
      live_fw[(0x7d4, None)] = {FW_VERSIONS[CAR.KIA_FORTE][(Ecu.eps, 0x7d4, None)][0]}
      assert match_fw_to_car_fuzzy(live_fw, "", FW_VERSIONS) == {CAR.KIA_FORTE}

  def test_fuzzy_excluded_platforms(self):
    # Asserts a list of platforms that will not fuzzy fingerprint with platform codes due to them being shared.
    # This list can be shrunk as we combine platforms and detect features
    excluded_platforms = {
      CAR.GENESIS_G70,            # shared platform code, part number, and date
      CAR.GENESIS_G70_2020,
    }
    excluded_platforms |= cars_with(HyundaiFlags.CANFD) - cars_with(HyundaiFlags.EV) - CANFD_FUZZY_WHITELIST  # shared platform codes

    platforms_with_shared_codes = set()
    for platform, fw_by_addr in FW_VERSIONS.items():
      car_fw = []
      for ecu, fw_versions in fw_by_addr.items():
        ecu_name, addr, sub_addr = ecu
        for fw in fw_versions:
          car_fw.append(CarParams.CarFw(ecu=ecu_name, fwVersion=fw, address=addr,
                                        subAddress=0 if sub_addr is None else sub_addr))

      CP = CarParams(carFw=car_fw)
      matches = match_fw_to_car_fuzzy(build_fw_dict(CP.carFw), CP.carVin, FW_VERSIONS)
      if len(matches) == 1:
        assert list(matches)[0] == platform
      else:
        platforms_with_shared_codes.add(platform)

    assert platforms_with_shared_codes == excluded_platforms - set(TACO_TORQUE_HACK_CARS.values())
