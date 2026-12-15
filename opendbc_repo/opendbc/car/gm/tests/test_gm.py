import unittest
from unittest.mock import patch

from opendbc.can import CANPacker
from opendbc.car import Bus, car_helpers, fw_versions, gen_empty_fingerprint
from opendbc.car.can_definitions import CanData
from opendbc.car.fingerprints import all_legacy_fingerprint_cars, eliminate_incompatible_cars
from opendbc.car.gm import gmcan
from opendbc.car.gm.fingerprints import FINGERPRINTS, FW_VERSIONS
from opendbc.car.gm.interface import CarInterface
from opendbc.car.gm.values import CAMERA_ACC_CAR, CAR, DBC, GM_RX_OFFSET, GM_SOFTWARE_MODULE_1_REQUEST, CanBus
from opendbc.car.structs import CarParams
from opendbc.testing import parameterized

CAMERA_DIAGNOSTIC_ADDRESS = 0x24b

# A 2017-18 Volt with the harness at its ASCM, and the ASCM's own messages on the camera bus
VOLT_ASCM_MESSAGES = {
  189: 7, 193: 8, 197: 8, 201: 8, 209: 7, 211: 2, 241: 6, 288: 5, 298: 8, 304: 1, 308: 4, 309: 8, 311: 8, 313: 8, 320: 3, 328: 1, 352: 5, 381: 6, 384: 4,
  386: 8, 388: 8, 451: 8, 452: 8, 453: 6, 479: 3, 481: 7, 485: 8, 489: 8, 493: 8, 497: 8, 500: 6, 501: 8, 528: 4, 532: 6, 560: 8, 562: 8, 563: 5, 565: 5,
  566: 5, 608: 8, 609: 6, 610: 6, 611: 6, 612: 8, 613: 8, 707: 8, 715: 8, 717: 5, 761: 7, 810: 8, 840: 5, 842: 5, 844: 8, 869: 4, 880: 6, 977: 8, 1001: 8,
  1017: 8, 1020: 8, 1033: 7, 1034: 7, 1217: 8, 1221: 5, 1233: 8, 1249: 8, 1265: 8, 1267: 1, 1280: 4, 1296: 4, 1300: 8, 1922: 7, 1930: 7
}
ASCM_MESSAGES = {0x180: 4, 0x2CB: 8, 0x370: 6}


def recognize(by_messages, messages, versions):
  fw = [CarParams.CarFw(ecu=ecu[0], address=ecu[1], subAddress=0, fwVersion=versions[0], brand="gm") for ecu, versions in versions.items()]
  finger = gen_empty_fingerprint()
  finger[0] = messages
  with patch.multiple(car_helpers, get_vin=lambda *a: (-1, -1, "0" * 17), get_present_ecus=lambda *a: set(), get_fw_versions_ordered=lambda *a: fw,
                      can_fingerprint=lambda *a: (by_messages, finger)):
    return car_helpers.fingerprint(lambda wait_for_one=False: [], lambda _: None, lambda _: None, None)[0]


def read_car_state(car_model, messages, camera_messages, *sent):
  CI = CarInterface(CarInterface.get_non_essential_params(car_model))
  can = [CanData(address, bytes(length), CanBus.POWERTRAIN) for address, length in messages.items()]
  can += [CanData(address, bytes(length), CanBus.CAMERA) for address, length in camera_messages.items()]
  for step in range(1, 6):
    CS = CI.update([(step * 10_000_000, [*can, *sent])])
  return CS


class TestGMCarState(unittest.TestCase):
  def test_light_brake_at_standstill(self):
    CP = CarInterface.get_params(CAR.CHEVROLET_BOLT_EUV, gen_empty_fingerprint(), [], False, False, False)
    packer = CANPacker(DBC[CP.carFingerprint][Bus.pt])

    for speed, brake_pressed, position, not_ready in ((0, 1, 19, True), (0, 1, 20, False), (0, 0, 0, False), (10, 1, 19, False)):
      with self.subTest(speed=speed, brake_pressed=brake_pressed, position=position):
        msgs = [
          packer.make_can_msg("EBCMWheelSpdRear", 0, {"RLWheelSpd": speed, "RRWheelSpd": speed}),
          packer.make_can_msg("ECMAcceleratorPos", 0, {"BrakePedalPos": position}),
          packer.make_can_msg("ECMEngineStatus", 0, {"BrakePressed": brake_pressed}),
        ]
        CI = CarInterface(CP)
        for i in range(2):
          CS = CI.update([(int(i * 1e8), [CanData(*msg) for msg in msgs])])

        self.assertEqual(CS.brakePressed, bool(brake_pressed))
        self.assertEqual(CS.carNotReady, not_ready)


class TestGMEscaladeESV(unittest.TestCase):
  def test_dashcam(self):
    for car_model, radar_bus, is_release, dashcam_only in (
      (CAR.CADILLAC_ESCALADE_ESV, FINGERPRINTS[CAR.CADILLAC_ESCALADE_ESV][0], True, False),
      (CAR.CADILLAC_ESCALADE_ESV_2016_CAD, FINGERPRINTS[CAR.CADILLAC_ESCALADE_ESV][0], False, False),
      (CAR.CADILLAC_ESCALADE_ESV_2016_CAD, FINGERPRINTS[CAR.CADILLAC_ESCALADE_ESV][0], True, True),
      (CAR.CADILLAC_ESCALADE_ESV_2016_CAD, {}, False, False),
    ):
      fingerprint = gen_empty_fingerprint()
      fingerprint[CanBus.OBSTACLE] = radar_bus
      assert CarInterface.get_params(car_model, fingerprint, [], False, is_release, False).dashcamOnly == dashcam_only, (car_model, is_release)


class TestGMFingerprint(unittest.TestCase):
  @parameterized("car_model, fingerprints", FINGERPRINTS.items())
  def test_can_fingerprints(self, car_model, fingerprints):
    assert len(fingerprints) > 0

    assert all(len(finger) for finger in fingerprints)

    # The camera can sometimes be communicating on startup
    if car_model in CAMERA_ACC_CAR:
      for finger in fingerprints:
        for required_addr in (CAMERA_DIAGNOSTIC_ADDRESS, CAMERA_DIAGNOSTIC_ADDRESS + GM_RX_OFFSET):
          assert finger.get(required_addr) == 8, required_addr

  def test_gas_regen_checksum(self):
    packer = CANPacker("gm_global_a_powertrain_generated")
    # Carry boundary when low byte and rolling counter are 0 (captured from 2021 Trailblazer stock camera)
    msg = gmcan.create_gas_regen_command(packer, 0, 154.0, 0, True, False)
    assert msg[1] == bytes.fromhex("0142c50000bd3b00")

    # Borrow boundary when low byte + rolling counter > 0x100
    msg = gmcan.create_gas_regen_command(packer, 0, 153.875, 2, True, False)
    assert msg[1] == bytes.fromhex("8142c4ff00bd3aff")


class TestGMFirmware(unittest.TestCase):
  @parameterized("car_model, ecus", FW_VERSIONS.items())
  def test_fw_versions_identify_the_car(self, car_model, ecus):
    for part_numbers in ecus.values():
      for part_number in part_numbers:
        class FakeQuery:
          """Stands in for the CAN query: only software module 1 returns the part number"""
          version = part_number

          def __init__(self, can_send, can_recv, bus, addrs, request, response, rx_offset):
            self.addrs, self.request = addrs, request

          def get_data(self, timeout):
            version = self.version if self.request[-1] == GM_SOFTWARE_MODULE_1_REQUEST else b"\x00"
            return {addr: version for addr in self.addrs}

        with patch.object(fw_versions, "IsoTpParallelQuery", FakeQuery):
          car_fw = fw_versions.get_fw_versions(lambda wait_for_one=False: [], lambda _: None, lambda _: None, query_brand="gm")

        _, candidates = fw_versions.match_fw_to_car(car_fw, vin="", allow_fuzzy=False)
        assert candidates == {car_model}

  def test_camera_settles_a_tie(self):
    # only what both cars send
    equinox, silverado = FINGERPRINTS[CAR.CHEVROLET_EQUINOX][1], FINGERPRINTS[CAR.CHEVROLET_SILVERADO][0]
    tied = {address: length for address, length in equinox.items() if silverado.get(address) == length}
    candidates = all_legacy_fingerprint_cars()
    for address, length in tied.items():
      candidates = eliminate_incompatible_cars(CanData(address, bytes(length), 0), candidates)
    assert {CAR.CHEVROLET_EQUINOX, CAR.CHEVROLET_SILVERADO} <= set(candidates)

    assert recognize(None, tied, {}) is None
    assert recognize(None, tied, FW_VERSIONS[CAR.CHEVROLET_EQUINOX]) == CAR.CHEVROLET_EQUINOX

  def test_messages_come_first(self):
    assert recognize(CAR.CHEVROLET_SILVERADO, FINGERPRINTS[CAR.CHEVROLET_SILVERADO][0], FW_VERSIONS[CAR.CHEVROLET_EQUINOX]) == CAR.CHEVROLET_SILVERADO


class TestGMVoltASCM(unittest.TestCase):
  def test_brake_pressed(self):
    packer = CANPacker("gm_global_a_powertrain_generated")
    for position, ecm_brake, pressed in ((7, 1, False), (8, 0, True)):
      CS = read_car_state(CAR.CHEVROLET_VOLT_ASCM, VOLT_ASCM_MESSAGES, ASCM_MESSAGES,
                          packer.make_can_msg("EBCMBrakePedalPosition", CanBus.POWERTRAIN, {"BrakePedalPosition": position}),
                          packer.make_can_msg("ECMEngineStatus", CanBus.POWERTRAIN, {"BrakePressed": ecm_brake}))
      assert CS.brakePressed == pressed, position

  def test_car_state(self):
    # it sends no ECMAcceleratorPos or AEBCmd, and its ACCCruiseState is always 0
    CS = read_car_state(CAR.CHEVROLET_VOLT_ASCM, VOLT_ASCM_MESSAGES, ASCM_MESSAGES)
    assert CS.canValid
    assert not CS.cruiseState.nonAdaptive

  def test_harness(self):
    for camera_bus, car_model in (
      (ASCM_MESSAGES, CAR.CHEVROLET_VOLT_ASCM),
      (ASCM_MESSAGES | {0x180: 8}, CAR.CHEVROLET_VOLT),
      ({0x180: 8}, CAR.CHEVROLET_VOLT),  # OBD-II harness, chassis bus
      ({0x180: 4, 0x320: 6}, CAR.CHEVROLET_VOLT),  # camera harness
      ({}, CAR.CHEVROLET_VOLT),
    ):
      fingerprint = gen_empty_fingerprint()
      fingerprint[CanBus.CAMERA] = camera_bus
      assert CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], False, False, False).carFingerprint == car_model, camera_bus

  def test_steers_like_volt(self):
    ascm, volt = (CarInterface(CarInterface.get_non_essential_params(car_model)) for car_model in (CAR.CHEVROLET_VOLT_ASCM, CAR.CHEVROLET_VOLT))
    for name in ("centerToFront", "minSteerSpeed", "steerActuatorDelay", "steerRatio", "tireStiffnessFactor", "wheelbase"):
      assert getattr(ascm.CP, name) == getattr(volt.CP, name), name
    assert ascm.CP.lateralTuning.to_dict() == volt.CP.lateralTuning.to_dict()
    assert ascm.get_steer_feedforward_function() == volt.get_steer_feedforward_function()
