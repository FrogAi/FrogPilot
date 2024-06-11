import os
import math
import hypothesis.strategies as st
from hypothesis import Phase, given, settings
import importlib
from parameterized import parameterized

from cereal import car, messaging
from opendbc.can.packer import CANPacker
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car import gen_empty_fingerprint
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.chrysler.values import CAR as CHRYSLER
from openpilot.selfdrive.car.fingerprints import all_known_cars
from openpilot.selfdrive.car.ford.values import CAR as FORD
from openpilot.selfdrive.car.fw_versions import FW_VERSIONS, FW_QUERY_CONFIGS
from openpilot.selfdrive.car.honda.values import CAR as HONDA
from openpilot.selfdrive.car.hyundai.values import CAR as HYUNDAI
from openpilot.selfdrive.car.gm.fingerprints import FALLBACK_FINGERPRINTS
from openpilot.selfdrive.car.gm.values import MODIFIED_CARS
from openpilot.selfdrive.car.interfaces import get_interface_attr
from openpilot.selfdrive.car.nissan.values import CAR as NISSAN
from openpilot.selfdrive.car.subaru.values import MODIFIED_CARS as SUBARU_MODIFIED_CARS
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.car.volkswagen.values import CAR as VOLKSWAGEN
from openpilot.selfdrive.controls.lib.latcontrol_angle import LatControlAngle
from openpilot.selfdrive.controls.lib.latcontrol_curvature import LatControlCurvature
from openpilot.selfdrive.controls.lib.latcontrol_pid import LatControlPID
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.selfdrive.controls.lib.longcontrol import LongControl
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from openpilot.selfdrive.test.fuzzy_generation import DrawType, FuzzyGenerator

ALL_ECUS = {ecu for ecus in FW_VERSIONS.values() for ecu in ecus.keys()}
ALL_ECUS |= {ecu for config in FW_QUERY_CONFIGS.values() for ecu in config.extra_ecus}

ALL_REQUESTS = {tuple(r.request) for config in FW_QUERY_CONFIGS.values() for r in config.requests}

MAX_EXAMPLES = int(os.environ.get('MAX_EXAMPLES', '40'))

# OPGM variables
CAR_MODELS = [*all_known_cars(), *FALLBACK_FINGERPRINTS, *MODIFIED_CARS.values()]

# RealFast variables
CAR_MODELS.append(CHRYSLER.RAM_1500_5TH_GEN_MODIFIED)

# FrogPilot variables
CAR_MODELS.extend(SUBARU_MODIFIED_CARS.values())


def get_fuzzy_car_interface_args(draw: DrawType) -> dict:
  # Fuzzy CAN fingerprints and FW versions to test more states of the CarInterface
  fingerprint_strategy = st.fixed_dictionaries({key: st.dictionaries(st.integers(min_value=0, max_value=0x800),
                                                                     st.integers(min_value=0, max_value=64)) for key in
                                                gen_empty_fingerprint()})

  # only pick from possible ecus to reduce search space
  car_fw_strategy = st.lists(st.sampled_from(sorted(ALL_ECUS)))

  params_strategy = st.fixed_dictionaries({
    'fingerprints': fingerprint_strategy,
    'car_fw': car_fw_strategy,
    'experimental_long': st.booleans(),
  })

  params: dict = draw(params_strategy)
  params['car_fw'] = [car.CarParams.CarFw(ecu=fw[0], address=fw[1], subAddress=fw[2] or 0,
                                          request=draw(st.sampled_from(sorted(ALL_REQUESTS))))
                      for fw in params['car_fw']]
  return params


class TestCarInterfaces:
  # FIXME: Due to the lists used in carParams, Phase.target is very slow and will cause
  #  many generated examples to overrun when max_examples > ~20, don't use it
  @parameterized.expand([(car,) for car in sorted(CAR_MODELS)])
  @settings(max_examples=MAX_EXAMPLES, deadline=None,
            phases=(Phase.reuse, Phase.generate, Phase.shrink))
  @given(data=st.data())
  def test_car_interfaces(self, car_name, data):
    CarInterface, CarController, CarState = interfaces[car_name]

    args = get_fuzzy_car_interface_args(data.draw)

    car_params = CarInterface.get_params(car_name, args['fingerprints'], args['car_fw'],
                                         experimental_long=args['experimental_long'], docs=False)
    car_interface = CarInterface(car_params, CarController, CarState)
    assert car_params
    assert car_interface

    assert car_params.mass > 1
    assert car_params.wheelbase > 0
    # centerToFront is center of gravity to front wheels, assert a reasonable range
    assert car_params.wheelbase * 0.3 < car_params.centerToFront < car_params.wheelbase * 0.7
    assert car_params.maxLateralAccel > 0

    # Longitudinal sanity checks
    assert len(car_params.longitudinalTuning.kiV) == len(car_params.longitudinalTuning.kiBP)

    # Lateral sanity checks
    if car_params.steerControlType != car.CarParams.SteerControlType.angle:
      tune = car_params.lateralTuning
      if tune.which() == 'pid':
        assert not math.isnan(tune.pid.kf) and tune.pid.kf > 0
        assert len(tune.pid.kpV) > 0 and len(tune.pid.kpV) == len(tune.pid.kpBP)
        assert len(tune.pid.kiV) > 0 and len(tune.pid.kiV) == len(tune.pid.kiBP)

      elif tune.which() == 'torque':
        assert not math.isnan(tune.torque.latAccelFactor) and tune.torque.latAccelFactor > 0
        assert not math.isnan(tune.torque.friction) and tune.torque.friction > 0

    cc_msg = FuzzyGenerator.get_random_msg(data.draw, car.CarControl, real_floats=True)
    # Run car interface
    now_nanos = 0
    CC = car.CarControl.new_message(**cc_msg)
    for _ in range(10):
      car_interface.update(CC, [])
      car_interface.apply(CC.as_reader(), now_nanos)
      now_nanos += DT_CTRL * 1e9  # 10 ms

    CC = car.CarControl.new_message(**cc_msg)
    CC.enabled = True
    for _ in range(10):
      car_interface.update(CC, [])
      car_interface.apply(CC.as_reader(), now_nanos)
      now_nanos += DT_CTRL * 1e9  # 10ms

    # Test controller initialization
    # TODO: wait until card refactor is merged to run controller a few times,
    #  hypothesis also slows down significantly with just one more message draw
    LongControl(car_params)
    if car_params.steerControlType == car.CarParams.SteerControlType.angle:
      LatControlAngle(car_params, car_interface)
    elif car_params.steerControlType == car.CarParams.SteerControlType.curvature:
      LatControlCurvature(car_params, car_interface)
    elif car_params.lateralTuning.which() == 'pid':
      LatControlPID(car_params, car_interface)
    elif car_params.lateralTuning.which() == 'torque':
      LatControlTorque(car_params, car_interface)

    # Test radar interface
    RadarInterface = importlib.import_module(f'selfdrive.car.{car_params.carName}.radar_interface').RadarInterface
    radar_interface = RadarInterface(car_params)
    assert radar_interface

    # Run radar interface once
    radar_interface.update([])
    if not car_params.radarUnavailable and radar_interface.rcp is not None and \
       hasattr(radar_interface, '_update') and hasattr(radar_interface, 'trigger_msg'):
      radar_interface._update([radar_interface.trigger_msg])

    # Test radar fault
    if not car_params.radarUnavailable and radar_interface.rcp is not None:
      cans = [messaging.new_message('can', 1).to_bytes() for _ in range(5)]
      rr = radar_interface.update(cans)
      assert rr is None or len(rr.errors) > 0

  def test_interface_attrs(self):
    """Asserts basic behavior of interface attribute getter"""
    num_brands = len(get_interface_attr('CAR'))
    assert num_brands >= 13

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

  @parameterized.expand([("BYD_ATTO_3", 0x1E2), ("TESLA_MODEL_3", 0x488)])
  def test_angle_steering_start(self, car_name, steer_addr):
    # safety starts from the measured angle, so the first command after engaging has to match the one sent while not steering
    CarInterface, CarController, CarState = interfaces[car_name]
    inactive, engaged = [], []
    for cmds, lat_active in ((inactive, False), (engaged, True)):
      car_interface = CarInterface(CarInterface.get_non_essential_params(car_name), CarController, CarState)
      car_interface.CS.out = car.CarState.new_message(steeringAngleDeg=10.).as_reader()
      CC = car.CarControl.new_message(latActive=lat_active).as_reader()
      for _ in range(4):
        _, can_sends = car_interface.apply(CC, 0)
        cmds.extend(dat for addr, _, dat, _ in can_sends if addr == steer_addr)

    assert engaged[0] == inactive[0]
    assert engaged[1] != inactive[1]

  @parameterized.expand([
    (FORD.FORD_BRONCO_SPORT_MK1, "PowertrainData_10", "TrnRng_D_Rq", {3, 5}),  # Drive, Low
    (HONDA.HONDA_CIVIC, "GEARBOX", "GEAR_SHIFTER", {8, 16}),  # D, S
    (HYUNDAI.HYUNDAI_SONATA, "LVR12", "CF_Lvr_Gear", {5, 8, 12}),  # D, S, T
    (NISSAN.NISSAN_ROGUE, "GEARBOX", "GEAR_SHIFTER", {4, 6}),  # D, L
    (TOYOTA.TOYOTA_COROLLA, "GEAR_PACKET", "GEAR", {0, 1}),  # D, S
    (TOYOTA.TOYOTA_RAV4_PRIME, "GEAR_PACKET_HYBRID", "GEAR", {3}),  # D
  ])
  def test_drivable_gears(self, car_name, message, signal, drivable_gears):
    CarInterface, CarController, CarState = interfaces[car_name]
    fingerprint = gen_empty_fingerprint()
    fingerprint[0][0x5A] = 8  # Fords with an automatic transmission

    car_interface = CarInterface(CarInterface.get_params(car_name, fingerprint, [], experimental_long=False, docs=False), CarController, CarState)
    packer = CANPacker(car_interface.cp.dbc_name.decode())

    for value in range(64):
      CS = car_interface.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg(message, 0, {signal: value})])])
      gear = car_interface.cp.vl[message][signal]

      assert ("wrongGear" not in [str(event.name) for event in CS.events]) == (gear in drivable_gears), gear

  @parameterized.expand([
    (FORD.FORD_BRONCO_SPORT_MK1, "DesiredTorqBrk", "AbsActv_B_Actl"),
    (HYUNDAI.HYUNDAI_SONATA, "TCS11", "ABS_ACT"),
    (VOLKSWAGEN.VOLKSWAGEN_GOLF_MK7, "ESP_21", "ESP_Eingriff"),
  ])
  def test_esp_active(self, car_name, message, signal):
    CarInterface, CarController, CarState = interfaces[car_name]
    car_interface = CarInterface(CarInterface.get_non_essential_params(car_name), CarController, CarState)
    packer = CANPacker(car_interface.cp.dbc_name.decode())

    for active in (False, True):
      CS = car_interface.update(car.CarControl.new_message(), [can_list_to_can_capnp([packer.make_can_msg(message, 0, {signal: active})])])

      assert ("espActive" in [str(event.name) for event in CS.events]) == active

  @parameterized.expand([("CHEVROLET_BOLT_EUV",), ("HYUNDAI_SONATA",), ("RIVIAN_R1",), ("TESLA_MODEL_3",)])
  def test_gas_pressed_since_command(self, car_name):
    # a command made before the driver pressed the gas has to go out as the first one openpilot makes once it has seen the press
    CarInterface, CarController, CarState = interfaces[car_name]
    before = car.CarControl.new_message(enabled=True, longActive=True, actuators={"accel": -1., "longControlState": "stopping"}).as_reader()
    after = car.CarControl.new_message(enabled=True, actuators={"longControlState": "stopping"}, cruiseControl={"override": True}).as_reader()
    for gas_pressed in (False, True):
      sent = []
      for CC in (before, after):
        CP = CarInterface.get_non_essential_params(car_name)
        CP.openpilotLongitudinalControl = True
        car_interface = CarInterface(CP, CarController, CarState)
        car_interface.update(CC, [])
        car_interface.CS.out = car.CarState.new_message(gasPressed=gas_pressed).as_reader()
        sent.append(car_interface.apply(CC, 0)[1])

      assert (sent[0] == sent[1]) == gas_pressed
