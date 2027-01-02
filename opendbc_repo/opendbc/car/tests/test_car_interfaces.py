import math
import unittest

from opendbc.car import DT_CTRL, CanData, gen_empty_fingerprint, structs
from opendbc.car.car_helpers import interfaces
from opendbc.car.fingerprints import FW_VERSIONS
from opendbc.car.fw_versions import FW_QUERY_CONFIGS
from opendbc.car.interfaces import CarInterfaceBase, get_interface_attr
from opendbc.car.values import PLATFORMS
from opendbc.testing import Fuzzy, fuzzy_test, parameterized

ALL_ECUS = tuple(sorted({ecu for ecus in FW_VERSIONS.values() for ecu in ecus} |
                        {ecu for config in FW_QUERY_CONFIGS.values() for ecu in config.extra_ecus}))

ALL_REQUESTS = tuple(sorted({tuple(r.request) for config in FW_QUERY_CONFIGS.values() for r in config.requests}))

# From panda/python/__init__.py
DLC_TO_LEN = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)


def get_fuzzy_car_interface(car_name: str, fuzzy: Fuzzy) -> CarInterfaceBase:
  fingerprint = dict(fuzzy.list(lambda: (fuzzy.integer(0, 0x800), fuzzy.choice(DLC_TO_LEN))))
  # reduce search space by duplicating CAN fingerprints across all buses
  fingerprints = dict.fromkeys(range(7), fingerprint)

  def generate_car_fw():
    ecu, address, sub_address = fuzzy.choice(ALL_ECUS)
    return structs.CarParams.CarFw(ecu=ecu, address=address, subAddress=sub_address or 0,
                                  request=fuzzy.choice(ALL_REQUESTS))

  # initialize car interface
  CarInterface = interfaces[car_name]
  car_params = CarInterface.get_params(car_name, fingerprints, fuzzy.list(generate_car_fw),
                                       alpha_long=fuzzy.boolean(), is_release=False, docs=False)
  return CarInterface(car_params)


def _make_car_test(car_name):
  @fuzzy_test(max_examples=15)
  def test(self, fuzzy):
    car_interface = get_fuzzy_car_interface(car_name, fuzzy)
    car_params = car_interface.CP.as_reader()

    assert car_params.rotationalInertiaPerMass > 0
    assert car_params.wheelbase > 0
    # centerToFront is center of gravity to front wheels, assert a reasonable range
    assert car_params.wheelbase * 0.3 < car_params.centerToFront < car_params.wheelbase * 0.7
    assert car_params.maxLateralAccel > 0

    # Longitudinal sanity checks
    assert len(car_params.longitudinalTuning.kiV) == len(car_params.longitudinalTuning.kiBP)

    # Lateral sanity checks
    if car_params.steerControlType not in (structs.CarParams.SteerControlType.angle, structs.CarParams.SteerControlType.curvature):
      tune = car_params.lateralTuning
      if tune.which() == 'pid':
        assert not math.isnan(tune.pid.kf) and tune.pid.kf >= 0
        assert len(tune.pid.kpV) > 0 and len(tune.pid.kpV) == len(tune.pid.kpBP)
        assert len(tune.pid.kiV) > 0 and len(tune.pid.kiV) == len(tune.pid.kiBP)

      elif tune.which() == 'torque':
        assert not math.isnan(tune.torque.latAccelFactor) and tune.torque.latAccelFactor > 0
        assert not math.isnan(tune.torque.friction) and tune.torque.friction > 0

    # Run car interface
    # TODO: generate random messages
    now_nanos = 0
    CC = structs.CarControl().as_reader()
    for _ in range(10):
      car_interface.update([])
      car_interface.apply(CC, now_nanos)
      now_nanos += int(DT_CTRL * 1e9)  # 10 ms

    CC = structs.CarControl()
    CC.enabled = True
    CC.latActive = True
    CC.longActive = True
    CC = CC.as_reader()
    for _ in range(10):
      car_interface.update([])
      car_interface.apply(CC, now_nanos)
      now_nanos += int(DT_CTRL * 1e9)  # 10ms

    # Test radar interface
    radar_interface = car_interface.RadarInterface(car_params)
    assert radar_interface

    # Run radar interface once
    radar_interface.update([])
    if radar_interface.rcp is not None:
      radar_interface._update(radar_interface.rcp, {radar_interface.trigger_msg})

    # Test radar fault
    if radar_interface.rcp is not None:
      cans = [(0, [CanData(0, b'', 0) for _ in range(5)])]
      rr = radar_interface.update(cans)
      assert rr is None or len(rr.errors) > 0

  return test


class TestCarInterfaces(unittest.TestCase):
  def test_interface_attrs(self):
    """Asserts basic behavior of interface attribute getter"""
    num_brands = len(get_interface_attr('CAR'))
    assert num_brands >= 12

    # Should return value for all brands when not combining, even if attribute doesn't exist
    ret = get_interface_attr('FAKE_ATTR')
    assert len(ret) == num_brands

    # Make sure we can combine dicts
    ret = get_interface_attr('DBC', combine_brands=True)
    assert len(ret) >= 160

    # We don't support combining non-dicts
    ret = get_interface_attr('CAR', combine_brands=True)
    assert len(ret) == 0

    # If brand has None value, it shouldn't return when ignore_none=True is specified
    none_brands = {b for b, v in get_interface_attr('FINGERPRINTS').items() if v is None}
    assert len(none_brands) >= 1

    ret = get_interface_attr('FINGERPRINTS', ignore_none=True)
    none_brands_in_ret = none_brands.intersection(ret)
    assert len(none_brands_in_ret) == 0, f'Brands with None values in ignore_none=True result: {none_brands_in_ret}'

  @parameterized("car_name, steer_addr", [("BYD_ATTO_3", 0x1E2), ("GENESIS_GV80_2025", 0x110), ("TESLA_MODEL_3", 0x488),
                                           ("TOYOTA_RAV4_TSS2_2023", 0x191)])
  def test_angle_steering_start(self, car_name, steer_addr):
    # safety starts from the measured angle, so the first command after engaging has to match the one sent while not steering
    CarInterface = interfaces[car_name]
    inactive, engaged = [], []
    for cmds, lat_active in ((inactive, False), (engaged, True)):
      car_interface = CarInterface(CarInterface.get_non_essential_params(car_name))
      car_interface.CS.out = structs.CarState(steeringAngleDeg=10.).as_reader()
      CC = structs.CarControl(latActive=lat_active).as_reader()
      for _ in range(4):
        _, can_sends = car_interface.apply(CC, 0)
        cmds.extend(dat for addr, dat, _ in can_sends if addr == steer_addr)

    assert engaged[0] == inactive[0]
    assert engaged[1] != inactive[1]

  @parameterized("car_name", ["ACURA_INTEGRA", "ACURA_RLX", "BUICK_BABYENCLAVE", "BYD_ATTO_3", "CADILLAC_ATS", "CHEVROLET_TRAX", "CHEVROLET_VOLT",
                              "CHEVROLET_VOLT_ASCM", "CHEVROLET_VOLT_CC", "FORD_F_150_MK14_5", "FORD_FUSION_MK2", "GENESIS_G70_2026", "GENESIS_G80_2ND_GEN",
                              "GENESIS_GV80_2025", "GMC_YUKON", "HONDA_CITY_7G_MMR", "HONDA_CRV_SA", "HONDA_FIT_4G", "HONDA_NVAN", "HONDA_ODYSSEY_RC5",
                              "HYUNDAI_ELANTRA_2024", "HYUNDAI_ELANTRA_HEV_2024", "HYUNDAI_IONIQ_5_PE", "HYUNDAI_IONIQ_9", "HYUNDAI_KONA_2022",
                              "HYUNDAI_KONA_2ND_GEN", "HYUNDAI_KONA_HEV_2ND_GEN", "HYUNDAI_PALISADE_2023", "HYUNDAI_SANTA_CRUZ_2025",
                              "HYUNDAI_SANTA_FE_5TH_GEN", "HYUNDAI_SANTA_FE_HEV_5TH_GEN", "HYUNDAI_SONATA_2024", "HYUNDAI_SONATA_HEV_2024",
                              "HYUNDAI_SONATA_LF_HYBRID", "HYUNDAI_TUCSON_2025", "HYUNDAI_TUCSON_4TH_GEN_US", "HYUNDAI_TUCSON_HEV_2025",
                              "HYUNDAI_TUCSON_PHEV_2025", "KIA_CARNIVAL_2025", "KIA_CEED_SPORTSWAGON", "KIA_EV6_2025", "KIA_EV9", "KIA_K4_2025", "KIA_K5_2025",
                              "KIA_K5_HEV_2024", "KIA_NIRO_PLUS_EV", "KIA_SELTOS_2023", "KIA_SORENTO_2024", "LINCOLN_NAVIGATOR_MK4", "MAZDA_CX5",
                              "PSA_PEUGEOT_208", "PSA_PEUGEOT_508", "RAM_HD_5TH_GEN", "SUBARU_CROSSTREK_2025", "SUBARU_FORESTER_PREGLOBAL", "TESLA_MODEL_S_HW1",
                              "TESLA_MODEL_X", "TOYOTA_GR_YARIS", "TOYOTA_WILDLANDER"])
  def test_dashcam_on_release(self, car_name):
    CarInterface = interfaces[car_name]
    fingerprint = gen_empty_fingerprint()
    if car_name == "CADILLAC_ATS":
      fingerprint[1][0x460] = 8  # without its radar any GM car at the ASCM only records on a release
    if car_name == "TESLA_MODEL_S_HW1":
      fingerprint[2][0x488] = 4  # without its camera it always only records
    if car_name == "TESLA_MODEL_X":
      fingerprint[2][0x489] = 8  # with older software it always only records
    CP = CarInterface.get_non_essential_params(car_name)
    if CP.brand == "hyundai" and CP.steerControlType == structs.CarParams.SteerControlType.angle:
      # the ones that steer by angle do so on this message from the camera
      fingerprint[2][0x110] = 32

    for is_release in (True, False):
      CP = CarInterface.get_params(car_name, fingerprint, [], alpha_long=False, is_release=is_release, docs=False)
      assert CP.dashcamOnly == is_release

  @parameterized("car_name", ["CHEVROLET_BOLT_EUV", "HYUNDAI_SONATA", "RIVIAN_R1", "TESLA_MODEL_3"])
  def test_gas_pressed_since_command(self, car_name):
    # a command made before the driver pressed the gas has to go out as the first one openpilot makes once it has seen the press
    CarInterface = interfaces[car_name]
    before = structs.CarControl(enabled=True, longActive=True, actuators={"accel": -1., "longControlState": "stopping"}).as_reader()
    after = structs.CarControl(enabled=True, actuators={"longControlState": "stopping"}, cruiseControl={"override": True}).as_reader()
    for gas_pressed in (False, True):
      sent = []
      for CC in (before, after):
        CP = CarInterface.get_non_essential_params(car_name)
        CP.openpilotLongitudinalControl = True
        car_interface = CarInterface(CP)
        car_interface.update([])
        car_interface.CS.out = structs.CarState(gasPressed=gas_pressed).as_reader()
        sent.append(car_interface.apply(CC, 0)[1])

      assert (sent[0] == sent[1]) == gas_pressed


for car_name in sorted(PLATFORMS):
  setattr(TestCarInterfaces, f'test_car_interfaces_{car_name}', _make_car_test(car_name))
