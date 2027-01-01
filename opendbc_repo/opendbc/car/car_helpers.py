import os
import time

from opendbc.car import gen_empty_fingerprint
from opendbc.car.can_definitions import CanRecvCallable, CanSendCallable
from opendbc.car.carlog import carlog
from opendbc.car.chrysler.values import PLATFORM_CODE_ECUS as CHRYSLER_PLATFORM_CODE_ECUS, UNTESTED_PARTS as CHRYSLER_UNTESTED_PARTS
from opendbc.car.structs import CarParams, CarParamsT
from opendbc.car.fingerprints import FW_VERSIONS, eliminate_incompatible_cars, all_legacy_fingerprint_cars, fallback_fingerprint, fits_messages
from opendbc.car.fw_versions import ObdCallback, build_fw_dict, get_fw_versions_ordered, get_present_ecus, match_fw_to_car, match_fw_to_car_fuzzy
from opendbc.car.gm.values import CAR as GM_CAR
from opendbc.car.honda.values import CAR as HONDA_CAR, UNTESTED_PARTS as HONDA_UNTESTED_PARTS
from opendbc.car.hyundai.values import UNTESTED_CAMERAS_AFTER, UNTESTED_PARTS as HYUNDAI_UNTESTED_PARTS, get_platform_codes
from opendbc.car.mock.values import CAR as MOCK
from opendbc.car.toyota.values import DSU_HARNESS_CAR, ToyotaFlags
from opendbc.car.values import BRANDS
from opendbc.car.vin import get_vin, is_valid_vin, VIN_UNKNOWN

FRAME_FINGERPRINT = 100  # 1s


def load_interfaces(brand_names):
  ret = {}
  for brand_name in brand_names:
    path = f'opendbc.car.{brand_name}'
    CarInterface = __import__(path + '.interface', fromlist=['CarInterface']).CarInterface
    for model_name in brand_names[brand_name]:
      ret[model_name] = CarInterface
  return ret


def _get_interface_names() -> dict[str, list[str]]:
  # returns a dict of brand name and its respective models
  brand_names = {}
  for brand in BRANDS:
    brand_name = brand.__module__.split('.')[-2]
    brand_names[brand_name] = [model.value for model in brand]

  return brand_names


# imports from directory opendbc/car/<name>/
interface_names = _get_interface_names()
interfaces = load_interfaces(interface_names)


def can_fingerprint(can_recv: CanRecvCallable) -> tuple[str | None, dict[int, dict]]:
  finger = gen_empty_fingerprint()
  candidate_cars = {i: all_legacy_fingerprint_cars() for i in [0, 1]}  # attempt fingerprint on both bus 0 and 1
  frame = 0
  car_fingerprint = None
  done = False

  while not done:
    # can_recv(wait_for_one=True) may return zero or multiple packets, so we increment frame for each one we receive
    can_packets = can_recv(wait_for_one=True)
    for can_packet in can_packets:
      for can in can_packet:
        # The fingerprint dict is generated for all buses, this way the car interface
        # can use it to detect a (valid) multipanda setup and initialize accordingly
        if can.src < 128:
          if can.src not in finger:
            finger[can.src] = {}
          finger[can.src][can.address] = len(can.dat)

        for b in candidate_cars:
          # Ignore extended messages and VIN query response.
          if can.src == b and can.address < 0x800 and can.address not in (0x7df, 0x7e0, 0x7e8):
            candidate_cars[b] = eliminate_incompatible_cars(can, candidate_cars[b])

      # if we only have one car choice and the time since we got our first
      # message has elapsed, exit
      for b in candidate_cars:
        if len(candidate_cars[b]) == 1 and frame > FRAME_FINGERPRINT:
          # fingerprint done
          car_fingerprint = candidate_cars[b][0]

      # bail if no cars left or we've been waiting for more than 2s
      failed = (all(len(cc) == 0 for cc in candidate_cars.values()) and frame > FRAME_FINGERPRINT) or frame > 200
      succeeded = car_fingerprint is not None
      done = failed or succeeded

      frame += 1

  return car_fingerprint, finger


# **** for use live only ****
def fingerprint(can_recv: CanRecvCallable, can_send: CanSendCallable, set_obd_multiplexing: ObdCallback,
                cached_params: CarParamsT | None) -> tuple[str | None, dict, str, list[CarParams.CarFw], CarParams.FingerprintSource, bool]:
  fixed_fingerprint = os.environ.get('FINGERPRINT', "")
  skip_fw_query = os.environ.get('SKIP_FW_QUERY', False)
  disable_fw_cache = os.environ.get('DISABLE_FW_CACHE', False)
  ecu_rx_addrs = set()

  start_time = time.monotonic()
  if not skip_fw_query:
    if cached_params is not None and cached_params.brand != "mock" and len(cached_params.carFw) > 0 and \
       (cached_params.carVin != VIN_UNKNOWN or os.environ.get("REPLAY")) and not disable_fw_cache:
      carlog.warning("Using cached CarParams")
      vin_rx_addr, vin_rx_bus, vin = -1, -1, cached_params.carVin
      car_fw = list(cached_params.carFw)
      cached = True
    else:
      carlog.warning("Getting VIN & FW versions")
      # enable OBD multiplexing for VIN query
      # NOTE: this takes ~0.1s and is relied on to allow sendcan subscriber to connect in time
      set_obd_multiplexing(True)
      # VIN query only reliably works through OBDII
      vin_rx_addr, vin_rx_bus, vin = get_vin(can_recv, can_send, (0, 1))
      ecu_rx_addrs = get_present_ecus(can_recv, can_send, set_obd_multiplexing)
      car_fw = get_fw_versions_ordered(can_recv, can_send, set_obd_multiplexing, vin, ecu_rx_addrs)
      cached = False

    exact_fw_match, fw_candidates = match_fw_to_car(car_fw, vin)
  else:
    vin_rx_addr, vin_rx_bus, vin = -1, -1, VIN_UNKNOWN
    exact_fw_match, fw_candidates, car_fw = True, set(), []
    cached = False

  if not is_valid_vin(vin):
    carlog.error({"event": "Malformed VIN", "vin": vin})
    vin = VIN_UNKNOWN
  carlog.warning("VIN %s", vin)

  # disable OBD multiplexing for CAN fingerprinting and potential ECU knockouts
  set_obd_multiplexing(False)

  fw_query_time = time.monotonic() - start_time

  # CAN fingerprint
  # drain CAN socket so we get the latest messages
  can_recv()
  car_fingerprint, finger = can_fingerprint(can_recv)

  exact_match = True
  source = CarParams.FingerprintSource.can

  # OPGM variables
  if car_fingerprint is None:
    car_fingerprint = fallback_fingerprint(finger[0])

  # If FW query returns exactly 1 candidate, use it
  # GMs that differ can have the same camera, so a GM's messages have to leave it open and fit
  if len(fw_candidates) == 1 and (not fw_candidates <= set(GM_CAR) or (car_fingerprint is None and fits_messages(list(fw_candidates)[0], finger[0]))):
    car_fingerprint = list(fw_candidates)[0]
    source = CarParams.FingerprintSource.fw
    exact_match = exact_fw_match

  if fixed_fingerprint:
    car_fingerprint = fixed_fingerprint
    source = CarParams.FingerprintSource.fixed

  carlog.error({"event": "fingerprinted", "car_fingerprint": str(car_fingerprint), "source": source, "fuzzy": not exact_match,
                "cached": cached, "fw_count": len(car_fw), "ecu_responses": list(ecu_rx_addrs), "vin_rx_addr": vin_rx_addr,
                "vin_rx_bus": vin_rx_bus, "fingerprints": repr(finger), "fw_query_time": fw_query_time})

  return car_fingerprint, finger, vin, car_fw, source, exact_match


def get_car(can_recv: CanRecvCallable, can_send: CanSendCallable, set_obd_multiplexing: ObdCallback, alpha_long_allowed: bool,
            is_release: bool, cached_params: CarParamsT | None = None, dsu_harness: bool = False, picked_platform: str | None = None):
  candidate, fingerprints, vin, car_fw, source, exact_match = fingerprint(can_recv, can_send, set_obd_multiplexing, cached_params)

  # FrogPilot variables
  if candidate is None and picked_platform in interfaces:
    candidate = picked_platform
    source = CarParams.FingerprintSource.fixed

  if candidate is None:
    carlog.error({"event": "car doesn't match any fingerprints", "fingerprints": repr(fingerprints)})
    candidate = "MOCK"

  CarInterface = interfaces[candidate]

  # FrogPilot variables
  if candidate in DSU_HARNESS_CAR and dsu_harness:
    flags = ToyotaFlags.DSU_HARNESS.value
  else:
    flags = 0

  CP: CarParams = CarInterface.get_params(candidate, fingerprints, car_fw, alpha_long_allowed, is_release, docs=False, flags=flags)
  CP.carVin = vin
  CP.carFw = car_fw
  CP.fingerprintSource = source
  CP.fuzzyFingerprint = not exact_match

  # Releases only record on these, since no drive shows FrogPilot steering one at freeway speed.
  # an unlisted Hyundai that matches by its camera's three character code can be a model year that isn't listed
  if CP.brand == "hyundai" and not exact_match and source == CarParams.FingerprintSource.fw and is_release:
    if any(date is not None and len(date) == 3 for _, date in get_platform_codes([fw.fwVersion for fw in car_fw if fw.ecu == CarParams.Ecu.fwdCamera])):
      CP.dashcamOnly = True

  # a Hyundai with one of these versions is a model or a model year that wasn't recognized before
  if CP.brand == "hyundai" and source == CarParams.FingerprintSource.fw and is_release:
    camera_dates = [date for _, date in get_platform_codes([fw.fwVersion for fw in car_fw if fw.ecu == CarParams.Ecu.fwdCamera]) if date is not None]
    untested_camera = any(date > UNTESTED_CAMERAS_AFTER.get(candidate, date) for date in camera_dates)
    if untested_camera or any(part in fw.fwVersion for fw in car_fw for part in HYUNDAI_UNTESTED_PARTS):
      CP.dashcamOnly = True

  if CP.brand == "chrysler" and source == CarParams.FingerprintSource.fw and is_release:
    # a Chrysler with untested parts, unless it's recognized without them
    known_fw = [fw for fw in car_fw if fw.fwVersion[:8] not in CHRYSLER_UNTESTED_PARTS.get(candidate, ())]
    if len(known_fw) < len(car_fw) and match_fw_to_car(known_fw, "", allow_exact=False, log=False)[1] != {candidate}:
      CP.dashcamOnly = True

    # a Chrysler known by its part numbers, with one that isn't listed for it, can be a car that isn't listed
    live_fw = build_fw_dict(car_fw, CP.brand)
    listed = {ecu[1:]: {fw[:8] for fw in fws} for ecu, fws in FW_VERSIONS[candidate].items() if ecu[0] in CHRYSLER_PLATFORM_CODE_ECUS}
    all_listed = all(fw[:8] in parts for addr, parts in listed.items() for fw in live_fw.get(addr, set()))
    known = all(match_fw_to_car_fuzzy(fw, CP.brand, log=False) for fw in (live_fw, build_fw_dict(known_fw, CP.brand)))
    if not exact_match and not all_listed and not known:
      CP.dashcamOnly = True

  # a Honda with untested parts, unless it's recognized without them
  if CP.brand == "honda" and source == CarParams.FingerprintSource.fw and is_release:
    known_fw = build_fw_dict([fw for fw in car_fw if fw.fwVersion not in HONDA_UNTESTED_PARTS], CP.brand)
    if known_fw != build_fw_dict(car_fw, CP.brand) and not match_fw_to_car_fuzzy(known_fw, CP.brand, log=False):
      CP.dashcamOnly = True

  # An update can change what a Tesla's steering message means, so a release only steers one whose version is listed, or that was picked by hand
  if CP.brand == "tesla" and not exact_match and source == CarParams.FingerprintSource.fw and is_release:
    CP.dashcamOnly = True

  # openpilot can't see whether a 2025's steering recall (NHTSA 25V582) was done
  if candidate == HONDA_CAR.ACURA_RDX_3G_MMR and is_release and vin[9] == "S":  # model year 2025
    CP.dashcamOnly = True

  return interfaces[CP.carFingerprint](CP)


def get_demo_car_params():
  platform = MOCK.MOCK
  CarInterface = interfaces[platform]
  CP = CarInterface.get_non_essential_params(platform)
  return CP
