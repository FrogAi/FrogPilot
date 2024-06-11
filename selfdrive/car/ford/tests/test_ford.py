import math
import random
from collections.abc import Iterable

import capnp
import pytest
from hypothesis import settings, given, strategies as st
from parameterized import parameterized

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.common.conversions import Conversions as CV
from openpilot.common.params import Params
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.fw_versions import build_fw_dict, match_fw_to_car
from openpilot.selfdrive.car.ford.carcontroller import CarController
from openpilot.selfdrive.car.ford.carstate import CarState
from openpilot.selfdrive.car.ford.interface import CarInterface
from openpilot.selfdrive.car.ford.radar_interface import RadarInterface
from openpilot.selfdrive.car.ford.values import CAR, CarControllerParams, DBC, FW_QUERY_CONFIG, FW_PATTERN, get_platform_codes
from openpilot.selfdrive.car.ford.fingerprints import FW_VERSIONS
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda import Panda
from panda.tests.libpanda import libpanda_py
from panda.tests.safety.test_ford import checksum

Ecu = car.CarParams.Ecu


ECU_ADDRESSES = {
  Ecu.eps: 0x730,          # Power Steering Control Module (PSCM)
  Ecu.abs: 0x760,          # Anti-Lock Brake System (ABS)
  Ecu.fwdRadar: 0x764,     # Cruise Control Module (CCM)
  Ecu.fwdCamera: 0x706,    # Image Processing Module A (IPMA)
  Ecu.engine: 0x7E0,       # Powertrain Control Module (PCM)
  Ecu.shiftByWire: 0x732,  # Gear Shift Module (GSM)
  Ecu.debug: 0x7D0,        # Accessory Protocol Interface Module (APIM)
}


ECU_PART_NUMBER = {
  Ecu.eps: [
    b"14D003",
  ],
  Ecu.abs: [
    b"2D053",
  ],
  Ecu.fwdRadar: [
    b"14D049",
  ],
  Ecu.fwdCamera: [
    b"14F397",  # Ford Q3
    b"14H102",  # Ford Q4
  ],
}


class TestFordFW:
  def test_fw_query_config(self):
    for (ecu, addr, subaddr) in FW_QUERY_CONFIG.extra_ecus:
      assert ecu in ECU_ADDRESSES, "Unknown ECU"
      assert addr == ECU_ADDRESSES[ecu], "ECU address mismatch"
      assert subaddr is None, "Unexpected ECU subaddress"

  @parameterized.expand(FW_VERSIONS.items())
  def test_fw_versions(self, car_model: str, fw_versions: dict[tuple[capnp.lib.capnp._EnumModule, int, int | None], Iterable[bytes]]):
    for (ecu, addr, subaddr), fws in fw_versions.items():
      assert ecu in ECU_PART_NUMBER, "Unexpected ECU"
      assert addr == ECU_ADDRESSES[ecu], "ECU address mismatch"
      assert subaddr is None, "Unexpected ECU subaddress"

      for fw in fws:
        assert len(fw) == 24, "Expected ECU response to be 24 bytes"

        match = FW_PATTERN.match(fw)
        assert match is not None, f"Unable to parse FW: {fw!r}"
        if match:
          part_number = match.group("part_number")
          assert part_number in ECU_PART_NUMBER[ecu], f"Unexpected part number for {fw!r}"

        codes = get_platform_codes([fw])
        assert 1 == len(codes), f"Unable to parse FW: {fw!r}"

  @settings(max_examples=100)
  @given(data=st.data())
  def test_platform_codes_fuzzy_fw(self, data):
    """Ensure function doesn't raise an exception"""
    fw_strategy = st.lists(st.binary())
    fws = data.draw(fw_strategy)
    get_platform_codes(fws)

  def test_platform_codes_spot_check(self):
    # Asserts basic platform code parsing behavior for a few cases
    results = get_platform_codes([
      b"JX6A-14C204-BPL\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      b"NZ6T-14F397-AC\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      b"PJ6T-14H102-ABJ\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      b"LB5A-14C204-EAC\x00\x00\x00\x00\x00\x00\x00\x00\x00",
    ])
    assert results == {(b"X6A", b"J"), (b"Z6T", b"N"), (b"J6T", b"P"), (b"B5A", b"L")}

  def test_fuzzy_match(self):
    for platform, fw_by_addr in FW_VERSIONS.items():
      # Ensure there's no overlaps in platform codes
      for _ in range(20):
        car_fw = []
        for ecu, fw_versions in fw_by_addr.items():
          ecu_name, addr, sub_addr = ecu
          fw = random.choice(fw_versions)
          car_fw.append({"ecu": ecu_name, "fwVersion": fw, "address": addr,
                         "subAddress": 0 if sub_addr is None else sub_addr})

        CP = car.CarParams.new_message(carFw=car_fw)
        matches = FW_QUERY_CONFIG.match_fw_to_car_fuzzy(build_fw_dict(CP.carFw), CP.carVin, FW_VERSIONS)
        assert matches == {platform}

  def test_match_fw_fuzzy(self):
    offline_fw = {
      (Ecu.eps, 0x730, None): [
        b"L1MC-14D003-AJ\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
        b"L1MC-14D003-AL\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      ],
      (Ecu.abs, 0x760, None): [
        b"L1MC-2D053-BA\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
        b"L1MC-2D053-BD\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      ],
      (Ecu.fwdRadar, 0x764, None): [
        b"LB5T-14D049-AB\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
        b"LB5T-14D049-AD\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      ],
      # We consider all model year hints for ECU, even with different platform codes
      (Ecu.fwdCamera, 0x706, None): [
        b"LB5T-14F397-AD\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
        b"NC5T-14F397-AF\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
      ],
    }
    expected_fingerprint = CAR.FORD_EXPLORER_MK6

    # ensure that we fuzzy match on all non-exact FW with changed revisions
    live_fw = {
      (0x730, None): {b"L1MC-14D003-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
      (0x760, None): {b"L1MC-2D053-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
      (0x764, None): {b"LB5T-14D049-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
      (0x706, None): {b"LB5T-14F397-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"},
    }
    candidates = FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fw, '', {expected_fingerprint: offline_fw})
    assert candidates == {expected_fingerprint}

    # model year hint in between the range should match
    live_fw[(0x706, None)] = {b"MB5T-14F397-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"}
    candidates = FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fw, '', {expected_fingerprint: offline_fw,})
    assert candidates == {expected_fingerprint}

    # unseen model year hint should not match
    live_fw[(0x760, None)] = {b"M1MC-2D053-XX\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"}
    candidates = FW_QUERY_CONFIG.match_fw_to_car_fuzzy(live_fw, '', {expected_fingerprint: offline_fw})
    assert len(candidates) == 0, "Should not match new model year hint"

  @parameterized.expand([CAR.FORD_EXPEDITION_MK4, CAR.FORD_F_150_LIGHTNING_MK1])
  def test_without_eps(self, platform):
    fw = {ecu: car.CarParams.CarFw(ecu=ecu, fwVersion=versions[0], address=address, brand="ford")
          for (ecu, address, _), versions in FW_VERSIONS[platform].items()}
    eps = fw.pop(Ecu.eps)
    assert match_fw_to_car(list(fw.values()), "") == (True, {platform})

    # one it doesn't know still counts
    eps.fwVersion = b"NL14-14D003-XX".ljust(24, b"\x00")
    assert match_fw_to_car([*fw.values(), eps], "", allow_fuzzy=False) == (True, set())

  @parameterized.expand([(b"ML3T-14H102-ABT", CAR.FORD_EXPEDITION_MK4), (b"RJ6T-14H102-BAH", CAR.LINCOLN_NAVIGATOR_MK4)])
  def test_navigator_by_camera(self, camera, platform):
    # what a 2023 Navigator answers. A 2023 Expedition's answers differ by the camera alone
    fw = {ecu: car.CarParams.CarFw(ecu=ecu, fwVersion=version.ljust(24, b"\x00"), address=ECU_ADDRESSES[ecu], brand="ford")
          for ecu, version in ((Ecu.eps, b"NL14-14D003-AE"), (Ecu.abs, b"PL14-2D053-AB"), (Ecu.fwdRadar, b"ML3T-14D049-AL"), (Ecu.fwdCamera, camera))}
    assert match_fw_to_car(list(fw.values()), "") == (True, {platform})
    assert match_fw_to_car([fw[ecu] for ecu in fw if ecu != Ecu.eps], "") == (True, {platform})

    # a version that isn't listed yet
    fw[Ecu.fwdCamera].fwVersion = (camera[:-1] + b"Z").ljust(24, b"\x00")
    assert match_fw_to_car(list(fw.values()), "") == (False, {platform})

  def test_tron_without_abs(self):
    fw = {ecu: car.CarParams.CarFw(ecu=ecu, fwVersion=versions[0], address=address, brand="ford")
          for (ecu, address, _), versions in FW_VERSIONS[CAR.FORD_F_150_MK14_5].items()}
    brakes = fw.pop(Ecu.abs)
    assert match_fw_to_car(list(fw.values()), "") == (True, {CAR.FORD_F_150_MK14_5})

    # the brakes' answer is only logged, so another truck's doesn't rule it out
    brakes.fwVersion = b"RL14-2D053-AA".ljust(24, b"\x00")
    brakes.logging = True
    assert match_fw_to_car([*fw.values(), brakes], "") == (True, {CAR.FORD_F_150_MK14_5})

    # without the brakes, a new version is too little to go by
    fw[Ecu.fwdCamera].fwVersion = b"SJ8T-14H102-ABS".ljust(24, b"\x00")
    assert match_fw_to_car(list(fw.values()), "") == (True, set())

  @parameterized.expand(FW_VERSIONS.items())
  def test_missing_ecu(self, platform, fw_by_addr):
    # no car is taken for another when a part that some don't answer with is missing
    for missing in FW_QUERY_CONFIG.non_essential_ecus:
      fw = [car.CarParams.CarFw(ecu=ecu, fwVersion=version, address=address, brand="ford")
            for (ecu, address, _), versions in fw_by_addr.items() if ecu != missing for version in versions]
      assert match_fw_to_car(fw, "", allow_fuzzy=False)[1] <= {platform}, missing


class TestFordRelease:
  @parameterized.expand([CAR.FORD_F_150_MK14_5, CAR.FORD_FUSION_MK2, CAR.LINCOLN_NAVIGATOR_MK4])
  def test_records(self, platform):
    for release in (False, True):
      Params().put_bool("IsReleaseBranch", release)

      assert CarInterface.get_params(platform, gen_empty_fingerprint(), [], experimental_long=False, docs=False).dashcamOnly == release


class TestFordCANFD:
  @parameterized.expand([
    (CAR.FORD_F_150_MK14, {}, False),
    (CAR.FORD_F_150_MK14, {0x186: 8, 0x3d6: 8}, False),
    (CAR.FORD_F_150_MK14, {0x186: 8, 0x3d6: 16}, True),
    (CAR.FORD_F_150_MK14, {0x186: 16, 0x3d6: 8}, True),
    (CAR.FORD_F_150_MK14_5, {0x186: 16, 0x3d6: 16}, False),
  ])
  def test_dashcam_only(self, car_model, camera_messages, dashcam_only):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2] = camera_messages

    CP = CarInterface.get_params(car_model, fingerprint, [], experimental_long=False, docs=False)

    assert CP.dashcamOnly == dashcam_only

  def test_metric_set_speed(self):
    CP = CarInterface.get_params(CAR.FORD_F_150_MK14, gen_empty_fingerprint(), [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    can = [
      packer.make_can_msg("Cluster_Info1_FD1", 0, {"MetricActv_B_Actl": 1}),
      packer.make_can_msg("EngBrakeData", 0, {"Veh_V_DsplyCcSet": 80}),
    ]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.cruiseState.speed == pytest.approx(80. * CV.KPH_TO_MS)


class TestFordCurvatureError:
  @parameterized.expand([
    (CAR.FORD_BRONCO_SPORT_MK1, 0x3D3, 1),
    (CAR.FORD_BRONCO_SPORT_MK1, 0x3D3, -1),
    (CAR.FORD_ESCAPE_MK4, 0x3D3, 1),
    (CAR.FORD_ESCAPE_MK4, 0x3D3, -1),
    (CAR.FORD_F_150_MK14, 0x3D6, 1),
    (CAR.FORD_F_150_MK14, 0x3D6, -1),
    (CAR.FORD_F_150_MK14_5, 0x3D6, 1),
    (CAR.FORD_F_150_MK14_5, 0x3D6, -1),
  ])
  def test_panda_never_refuses_steering(self, platform, address, direction):
    """Brakes in a curve, straightens out, and runs the controller against the panda's own code, with each turn rate landing just before a new speed"""
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])
    safety = libpanda_py.libpanda
    safety.set_safety_hooks(CP.safetyConfigs[-1].safetyModel.raw, CP.safetyConfigs[-1].safetyParam)
    safety.init_tests()

    speed, sent, refused = 24.0, 0, 0
    for frame in range(800):
      safety.set_timer(frame * 10_000)
      yaw_rate = 0.09 * direction * min(frame / 300, (800 - frame) / 100, 1.0)
      can = [packer.make_can_msg("Yaw_Data_FD1", 0, {"VehYaw_W_Actl": yaw_rate, "VehYawWActl_D_Qf": 3, "VehRollYaw_No_Cnt": frame % 256})]
      if frame % 2 == 0:
        if frame > 300:
          speed = max(speed - 0.06, 11.0)  # 3 m/s^2
        reading = (speed + (0.03 if frame % 4 else -0.03)) * CV.MS_TO_KPH
        can += [packer.make_can_msg("BrakeSysFeatures", 0, {"Veh_V_ActlBrk": reading, "VehVActlBrk_D_Qf": 3, "VehVActlBrk_No_Cnt": frame // 2 % 16}),
                packer.make_can_msg("EngVehicleSpThrottle2", 0, {"Veh_V_ActlEng": reading, "VehVActlEng_D_Qf": 3})]
      can = [checksum(msg) for msg in can]
      for addr, _, dat, bus in can:
        assert safety.safety_rx_hook(libpanda_py.make_CANPacket(addr, bus, dat))
      safety.set_controls_allowed(True)
      CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

      # once the car has its speed, ask for more than it's turning
      CC = car.CarControl.new_message(enabled=True, latActive=frame > 100, actuators={"curvature": -0.02 * direction})
      for addr, _, dat, bus in CI.apply(CC.as_reader(), 0)[1]:
        if addr == address:
          sent += 1
          refused += not safety.safety_tx_hook(libpanda_py.make_CANPacket(addr, bus, dat))

    assert sent == 160
    assert refused == 0, f"{refused} of {sent} refused"


class TestFordDashSpeed:
  def shown(self, platform, kph, dash=None):
    """The dash speed in km/h after two seconds at one speed. Without a dash the car never sends its scale and offset"""
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    for frame in range(200):
      can = [packer.make_can_msg("BrakeSysFeatures", 0, {"Veh_V_ActlBrk": kph, "VehVActlBrk_D_Qf": 3})]
      if dash is not None and frame % 10 == 0:
        can.append(packer.make_can_msg("Cluster_Info_3_FD1", 0, {"DISPLAY_SPEED_SCALING": dash[0], "DISPLAY_SPEED_OFFSET": dash[1]}))
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    return CS.vEgoCluster * CV.MS_TO_KPH, CS.vEgo * CV.MS_TO_KPH

  def test_can_valid_without_the_message(self):
    CP = CarInterface.get_params(CAR.FORD_F_150_MK14, gen_empty_fingerprint(), [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    can = [packer.make_can_msg(name, 0, {}) for name in CI.cp.vl if isinstance(name, str) and name != "Cluster_Info_3_FD1"]
    for _ in range(10):
      CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CI.cp.can_valid

  def test_matches_the_dash(self):
    # an F-150 whose own cruise held 55 mph. The shown speed is held steady within half a km/h
    cluster, speed = self.shown(CAR.FORD_F_150_MK14, 87.13, (100.5, 1.0))

    assert cluster == pytest.approx(88.57, abs=0.51)
    assert (round(cluster * CV.KPH_TO_MPH), round(speed * CV.KPH_TO_MPH)) == (55, 54)

  def test_stopped(self):
    assert self.shown(CAR.FORD_F_150_MK14, 0.0, (100.5, 1.0))[0] == 0.0

  @parameterized.expand([CAR.FORD_F_150_MK14, CAR.FORD_ESCAPE_MK4])
  def test_without_the_message(self, platform):
    cluster, speed = self.shown(platform, 87.13)

    assert cluster == pytest.approx(speed, abs=0.51)


class TestFordDistanceBars:
  def test_shown_after_change(self):
    CP = CarInterface.get_params(CAR.FORD_BRONCO_SPORT_MK1, gen_empty_fingerprint(), [], experimental_long=True, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("ACCDATA_3", 0)], 0)

    shown = []
    for distance_bars in (2, 3):
      CC = car.CarControl.new_message()
      CC.hudControl.leadDistanceBars = distance_bars

      for _ in range(500):
        _, sends = CI.apply(CC.as_reader(), 0)
        parser.update_strings([can_list_to_can_capnp(sends)])
        shown.append(parser.vl["ACCDATA_3"]["AccTGap_B_Dsply"])

    assert shown == ([1] * 400 + [0] * 100) * 2


class TestFordLongitudinal:
  def send(self, asked, v_ego, pitch=0., platform=CAR.FORD_BRONCO_SPORT_MK1):
    """The brake and gas message for each acceleration asked, in m/s^2, 50 times a second. None is openpilot off"""
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [], experimental_long=True, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])
    CI.CS.out = car.CarState.new_message(vEgo=v_ego).as_reader()
    parser = CANParser(DBC[CP.carFingerprint]["pt"], [("ACCDATA", 0)], 0)

    sent = []
    for accel in asked:
      CC = car.CarControl.new_message(longActive=accel is not None, actuators={"accel": accel or 0.}, orientationNED=[0., pitch, 0.])
      for _ in range(CarControllerParams.ACC_CONTROL_STEP):
        parser.update_strings([can_list_to_can_capnp(CI.apply(CC.as_reader(), 0)[1])])
      sent.append(dict(parser.vl["ACCDATA"]))

    return sent

  @parameterized.expand([
    (20., [-0.7, -0.4, -0.2, -0.4], 0., [1, 1, 0, 0]),
    (20., [0.3], -0.1, [1]),
    # still speeding up
    (20., [1., -3.5], 0., [0, 0]),
    # creeping
    (2., [-0.2, None], 0., [1, 0]),
  ])
  def test_brake_request(self, v_ego, asked, pitch, requested):
    for signal in ("AccBrkDecel_B_Rq", "AccBrkPrchg_B_Rq"):
      assert [sent[signal] for sent in self.send(asked, v_ego, pitch)] == requested, signal

  @parameterized.expand([(-1., 2., -1.3), (-3.3, 0., -3.5), (0.1, 0., -0.2)])
  def test_creep(self, asked, v_ego, brakes):
    # an engine keeps pushing a stopping car
    assert self.send([asked] * 60, v_ego)[-1]["AccBrkTot_A_Rq"] == pytest.approx(brakes, abs=0.01)

  def test_creep_on_another_car(self):
    assert self.send([-1.] * 60, 0., platform=CAR.FORD_ESCAPE_MK4)[-1]["AccBrkTot_A_Rq"] == pytest.approx(-1.6, abs=0.01)

  def test_full_brake_takes_a_second(self):
    brakes = [sent["AccBrkTot_A_Rq"] for sent in self.send([-3.5] * 50 + [0.], 20.)]

    assert [brakes[24], brakes[49], brakes[50]] == pytest.approx([-1.75, -3.5, 0.], abs=0.01)

  @parameterized.expand([(3., 2.), (-0.2, -0.2), (-1., -5.)])
  def test_gas(self, asked, gas):
    # the extra braking for creep stays out of the gas
    assert self.send([asked], 0.)[-1]["AccPrpl_A_Rq"] == pytest.approx(gas, abs=0.01)

  @parameterized.expand([
    (20., [-0.55], 0., -0.5),
    (20., [-0.7, -0.4], 0., -5.),
    # pulling away down a hill, by more and by less than the hill gives
    (4., [-0.7, 0.6], -0.05, 0.6),
    (4., [-0.7, 0.45], -0.05, -5.),
    # creeping
    (2., [-0.7, 0.1], 0., 0.1),
  ])
  def test_gas_with_brakes(self, v_ego, asked, pitch, gas):
    assert self.send(asked, v_ego, pitch)[-1]["AccPrpl_A_Rq"] == pytest.approx(gas, abs=0.01)


class TestFordOvershoot:
  def steer(self, platform, asked, on_frame=0):
    """The turn sent for each one asked, in m/s^2, at 20 m/s with the car turning as asked"""
    CP = CarInterface.get_params(platform, gen_empty_fingerprint(), [], experimental_long=False, docs=False)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    sent = []
    for frame, lateral_accel in enumerate(asked):
      can = [packer.make_can_msg("BrakeSysFeatures", 0, {"Veh_V_ActlBrk": 20. * CV.MS_TO_KPH}),
             packer.make_can_msg("Yaw_Data_FD1", 0, {"VehYaw_W_Actl": -lateral_accel / 20.})]
      CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])
      CC = car.CarControl.new_message(latActive=frame >= on_frame, actuators={"curvature": lateral_accel / 20. ** 2})
      sent.append(CI.apply(CC.as_reader(), 0)[0].curvature * 20. ** 2)

    return sent

  def test_small_swing(self):
    asked = [0.1 * math.sin(frame / 50) for frame in range(1000)]

    assert max(map(abs, self.steer(CAR.FORD_BRONCO_SPORT_MK1, asked))) < 0.03
    assert self.steer(CAR.FORD_ESCAPE_MK4, asked)[::5] == pytest.approx(asked[::5], abs=1e-3)

  def test_turning_on_in_a_curve(self):
    # 20 s of the curve by hand, then 2 s for the steering to come up to it
    assert self.steer(CAR.FORD_BRONCO_SPORT_MK1, [1.0] * 2200, on_frame=2000)[-1] == pytest.approx(1.0, abs=0.02)


class TestFordRadar:
  # Distance (m), azimuth (rad), and relative speed (m/s) of a car ahead
  LEAD = (60., 0., -5.)

  def setup_method(self):
    CP = CarInterface.get_params(CAR.FORD_BRONCO_SPORT_MK1, gen_empty_fingerprint(), [], experimental_long=True, docs=False)
    self.RI = RadarInterface(CP)
    self.packer = CANPacker(DBC[CP.carFingerprint]["radar"])

  def update(self, scan_indexes, detections, range_coverages=(42, 164, 45, 175)):
    """Every 30 ms, the radar sends a header and 64 detections from the next of its four scan modes"""
    radar_data = []
    for scan_index in scan_indexes:
      messages = [
        self.packer.make_can_msg("MRR_Header_InformationDetections", 1, {"CAN_SCAN_INDEX": scan_index}),
        self.packer.make_can_msg("MRR_Header_SensorCoverage", 1, {"CAN_RANGE_COVERAGE": range_coverages[scan_index]}),
      ]
      for i in range(1, 65):
        dist, azimuth, rate = detections[i - 1] if i <= len(detections) else (0., 0., 0.)
        messages.append(self.packer.make_can_msg(f"MRR_Detection_{i:03d}", 1, {
          f"CAN_DET_AZIMUTH_{i:02d}": azimuth,
          f"CAN_DET_RANGE_{i:02d}": dist,
          f"CAN_DET_RANGE_RATE_{i:02d}": rate,
          f"CAN_DET_VALID_LEVEL_{i:02d}": i <= len(detections),
          f"CAN_SCAN_INDEX_2LSB_{i:02d}": scan_index,
        }))

      radar_data += [self.RI.update([can_list_to_can_capnp(can)]) for can in (messages, [], [])]

    return [data for data in radar_data if data is not None]

  def test_unavailable(self):
    # This radar is only used with openpilot longitudinal
    CP = CarInterface.get_params(CAR.FORD_BRONCO_SPORT_MK1, gen_empty_fingerprint(), [], experimental_long=False, docs=False)

    assert CP.radarUnavailable

  def test_points(self):
    (lead,) = self.update([0, 1, 2, 3] * 3, [self.LEAD])[-1].points

    # The detections of one car make one point, at the closest of them, and it stays the same car as it moves
    (point,) = self.update([0, 1, 2, 3] * 3, [(58., 0.01, -5.), (58.5, 0., -5.), (59., -0.01, -5.)])[-1].points

    assert (point.dRel, point.yRel, point.vRel) == pytest.approx((58., 0., -5.), abs=0.03)
    assert point.trackId == lead.trackId

    # A car to the left is another one
    points = self.update([0, 1, 2, 3] * 3, [(58., 0., -5.), (40., -0.1, 2.)])[-1].points
    (left,) = (point for point in points if point.trackId != lead.trackId)

    assert (left.dRel, left.yRel, left.vRel) == pytest.approx((39.8, 3.99, 2.), abs=0.03)

    assert not len(self.update([0, 1, 2, 3] * 3, [])[-1].points)

  def test_scan_modes(self):
    # The first two scans aren't used, and the long range one can see the road up close
    for scan_index, dist, points in ((1, 60., 0), (2, 20., 1), (3, 20., 0), (3, 60., 1)):
      self.setup_method()

      for i in [0, 1, 2, 3] * 3:
        radar_data = self.update([i], [(dist, 0., -5.)] if i == scan_index else [])

      assert len(radar_data[-1].points) == points, (scan_index, dist)

  def test_update_rate(self):
    self.update([0, 1, 2, 3] * 2, [self.LEAD])

    # 3 s at the 20 updates a second that radard expects
    assert len(self.update([0, 1, 2, 3] * 25, [self.LEAD])) == 60

    # A silent radar has to stop the updates, since that's what gives the radar fault
    updates = [self.RI.update([can_list_to_can_capnp([])]) for _ in range(100)]

    assert updates[30:] == [None] * 70

  def test_reverse(self):
    self.update([0, 1, 2, 3] * 2, [self.LEAD])

    # In reverse, the radar sends its last messages over and over
    radar_data = self.update([3] * 10, [self.LEAD])[-1]

    assert [str(error) for error in radar_data.errors] == ["radarUnavailableTemporary"]
    assert not len(radar_data.points)

    assert len(self.update([0, 1, 2, 3] * 3, [self.LEAD])[-1].points) == 1

  def test_wrong_config(self):
    # A wrong range now and then is only a lost header
    for range_coverages, errors in (((42, 164, 45, 45), []), ((42, 164, 100, 100), ["wrongConfig"])):
      radar_data = self.update([0, 1, 2, 3] * 4, [self.LEAD], range_coverages)[-1]

      assert [str(error) for error in radar_data.errors] == errors


class TestFordTron:
  def setup_method(self):
    fingerprint = gen_empty_fingerprint()
    fingerprint[2] = {0x186: 16, 0x3d6: 16}
    self.CP = CarInterface.get_params(CAR.FORD_F_150_MK14_5, fingerprint, [], experimental_long=True, docs=False)

  def test_stock_acc(self):
    assert not self.CP.experimentalLongitudinalAvailable
    assert not self.CP.openpilotLongitudinalControl
    assert self.CP.safetyConfigs[-1].safetyParam == Panda.FLAG_FORD_CANFD | Panda.FLAG_FORD_TRON

  def test_sent_messages(self):
    # steering and lane aid alone, with zeros for the signature
    CI = CarInterface(self.CP, CarController, CarState)
    CI.update(car.CarControl.new_message(), [])

    CC = car.CarControl.new_message().as_reader()
    sent = {(addr, bus, dat[8:]) for _ in range(CarControllerParams.LKAS_UI_STEP) for addr, _, dat, bus in CI.apply(CC, 0)[1]}

    assert sent == {(0x3CA, 0, bytes(8)), (0x3D6, 0, bytes(8))}
