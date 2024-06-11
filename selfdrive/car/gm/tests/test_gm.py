import pytest

from panda import Panda
from parameterized import parameterized

from cereal import car, log, messaging
from opendbc.can.packer import CANPacker
from openpilot.common.params import Params
from openpilot.selfdrive.car import car_helpers, fw_versions, gen_empty_fingerprint
from openpilot.selfdrive.car.fingerprints import all_legacy_fingerprint_cars, eliminate_incompatible_cars
from openpilot.selfdrive.car.gm import gmcan
from openpilot.selfdrive.car.gm.carcontroller import CarController
from openpilot.selfdrive.car.gm.carstate import CarState
from openpilot.selfdrive.car.gm.fingerprints import FINGERPRINTS, FW_VERSIONS
from openpilot.selfdrive.car.gm.interface import CarInterface
from openpilot.selfdrive.car.gm.radar_interface import CAMERA_DATA_HEADER_MSG, RADAR_HEADER_MSG
from openpilot.selfdrive.car.gm.values import CAMERA_ACC_CAR, CAR, DBC, GM_RX_OFFSET, GM_SOFTWARE_MODULE_1_REQUEST, SDGM_CAR, CanBus, GMSafetyFlags
from openpilot.selfdrive.pandad import can_list_to_can_capnp

CAMERA_DIAGNOSTIC_ADDRESS = 0x24b

# A 2017-18 Volt with the harness at its ASCM, and the ASCM's own messages on the camera bus
VOLT_ASCM_MESSAGES = {
  189: 7, 193: 8, 197: 8, 201: 8, 209: 7, 211: 2, 241: 6, 288: 5, 298: 8, 304: 1, 308: 4, 309: 8, 311: 8, 313: 8, 320: 3, 328: 1, 352: 5, 381: 6, 384: 4,
  386: 8, 388: 8, 451: 8, 452: 8, 453: 6, 479: 3, 481: 7, 485: 8, 489: 8, 493: 8, 497: 8, 500: 6, 501: 8, 528: 4, 532: 6, 560: 8, 562: 8, 563: 5, 565: 5,
  566: 5, 608: 8, 609: 6, 610: 6, 611: 6, 612: 8, 613: 8, 707: 8, 715: 8, 717: 5, 761: 7, 810: 8, 840: 5, 842: 5, 844: 8, 869: 4, 880: 6, 977: 8, 1001: 8,
  1017: 8, 1020: 8, 1033: 7, 1034: 7, 1217: 8, 1221: 5, 1233: 8, 1249: 8, 1265: 8, 1267: 1, 1280: 4, 1296: 4, 1300: 8, 1922: 7, 1930: 7
}
ASCM_MESSAGES = {0x180: 4, 0x2CB: 8, 0x370: 6}


def gm_params(candidate, obstacle_message=None, pedal=False):
  fingerprint = gen_empty_fingerprint()

  if obstacle_message is not None:
    fingerprint[CanBus.OBSTACLE][obstacle_message] = 8

  if pedal:
    fingerprint[CanBus.CAMERA][0x180] = 4
    fingerprint[CanBus.POWERTRAIN][0x201] = 6

  return CarInterface.get_params(candidate, fingerprint, [], experimental_long=False, docs=False)


def drive_volt(direction):
  fingerprint = gen_empty_fingerprint()
  fingerprint[CanBus.OBSTACLE][RADAR_HEADER_MSG] = 7

  CP = CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], experimental_long=False, docs=False)
  CI = CarInterface(CP, CarController, CarState)
  packer = CANPacker(DBC[CP.carFingerprint]["pt"])

  CC = car.CarControl.new_message()
  can = [packer.make_can_msg("EBCMWheelSpdFront", CanBus.POWERTRAIN, {"FLWheelSpd": 18, "FRWheelSpd": 18}),
         packer.make_can_msg("EBCMWheelSpdRear", CanBus.POWERTRAIN, {"RLWheelDir": direction, "RLWheelSpd": 18, "RRWheelDir": direction, "RRWheelSpd": 18})]
  CS = CI.update(CC, [can_list_to_can_capnp(can)])

  return CS, CI.apply(CC.as_reader(), 0)[1]


def recognize(mocker, by_messages, messages, versions):
  fw = [car.CarParams.CarFw(ecu=ecu[0], address=ecu[1], subAddress=0, fwVersion=versions[0], brand="gm") for ecu, versions in versions.items()]
  finger = gen_empty_fingerprint()
  finger[0] = messages

  mocker.patch.multiple(car_helpers, get_vin=lambda *args: (-1, -1, "0" * 17), get_present_ecus=lambda *args, **kwargs: set(),
                        get_fw_versions_ordered=lambda *args, **kwargs: fw, set_obd_multiplexing=lambda *args: None,
                        can_fingerprint=lambda *args: (by_messages, finger))
  mocker.patch.object(car_helpers.messaging, "drain_sock_raw")

  return car_helpers.fingerprint(None, None, 1)[0]


class TestGMEscaladeESV:
  @parameterized.expand([
    (CAR.CADILLAC_ESCALADE_ESV, RADAR_HEADER_MSG, True, False),
    (CAR.CADILLAC_ESCALADE_ESV_2016_CAD, RADAR_HEADER_MSG, False, False),
    (CAR.CADILLAC_ESCALADE_ESV_2016_CAD, RADAR_HEADER_MSG, True, True),
    (CAR.CADILLAC_ESCALADE_ESV_2016_CAD, None, False, False),
  ])
  def test_dashcam(self, candidate, radar_message, release, dashcam_only):
    Params().put_bool("IsReleaseBranch", release)

    assert gm_params(candidate, radar_message).dashcamOnly == dashcam_only


class TestGMFingerprint:
  @parameterized.expand(FINGERPRINTS.items())
  def test_can_fingerprints(self, car_model, fingerprints):
    assert len(fingerprints) > 0

    assert all(len(finger) for finger in fingerprints)

    # The camera can sometimes be communicating on startup
    if car_model in CAMERA_ACC_CAR:
      for finger in fingerprints:
        for required_addr in (CAMERA_DIAGNOSTIC_ADDRESS, CAMERA_DIAGNOSTIC_ADDRESS + GM_RX_OFFSET):
          assert finger.get(required_addr) == 8, required_addr


class TestGMFirmware:
  def test_fw_versions_identify_the_car(self, mocker):
    for car_model, ecus in FW_VERSIONS.items():
      for part_numbers in ecus.values():
        for part_number in part_numbers:
          class FakeQuery:
            """Stands in for the CAN query: only software module 1 returns the part number"""
            version = part_number

            def __init__(self, sendcan, logcan, bus, addrs, request, response, rx_offset, debug):
              self.addrs, self.request = addrs, request

            def get_data(self, timeout):
              version = self.version if self.request[-1] == GM_SOFTWARE_MODULE_1_REQUEST else b"\x00"
              return {addr: version for addr in self.addrs}

          mocker.patch.object(fw_versions, "IsoTpParallelQuery", FakeQuery)
          car_fw = fw_versions.get_fw_versions(None, None, query_brand="gm")

          _, candidates = fw_versions.match_fw_to_car(car_fw, "", allow_fuzzy=False)
          assert candidates == {car_model}

  def test_camera_settles_a_tie(self, mocker):
    # only what both cars send
    equinox, silverado = FINGERPRINTS[CAR.CHEVROLET_EQUINOX][1], FINGERPRINTS[CAR.CHEVROLET_SILVERADO][0]
    tied = {address: length for address, length in equinox.items() if silverado.get(address) == length}
    candidates = all_legacy_fingerprint_cars()
    for address, length in tied.items():
      candidates = eliminate_incompatible_cars(log.CanData.new_message(address=address, dat=bytes(length)), candidates)
    assert {CAR.CHEVROLET_EQUINOX, CAR.CHEVROLET_SILVERADO} <= set(candidates)

    assert recognize(mocker, None, tied, {}) is None
    # with the answer to the VIN query, which isn't on any list
    assert recognize(mocker, None, {**tied, 0x7e8: 8}, FW_VERSIONS[CAR.CHEVROLET_EQUINOX]) == CAR.CHEVROLET_EQUINOX

  def test_messages_come_first(self, mocker):
    messages = FINGERPRINTS[CAR.CHEVROLET_SILVERADO][0]

    assert recognize(mocker, CAR.CHEVROLET_SILVERADO, messages, FW_VERSIONS[CAR.CHEVROLET_EQUINOX]) == CAR.CHEVROLET_SILVERADO


class TestGMGasCommand:
  def test_checksum(self):
    packer = CANPacker(DBC[CAR.CHEVROLET_TRAILBLAZER]["pt"])

    # From a 2021 Trailblazer's own camera, where the command's last byte and the counter are both 0
    assert gmcan.create_gas_regen_command(packer, CanBus.POWERTRAIN, 2208, 0, True, False)[2] == bytes.fromhex("0142c50000bd3b00")


class TestGMRadarStartup:
  def test_gateway_car(self):
    Params().put_bool("IsReleaseBranch", True)

    assert not gm_params(CAR.CHEVROLET_VOLT, CAMERA_DATA_HEADER_MSG).dashcamOnly

  def test_other_cars(self, mocker):
    mocker.patch("openpilot.selfdrive.car.gm.interface.PEDAL_CAR", set(CAR))

    cases = [(CAR.CHEVROLET_VOLT, True)]
    for candidate in sorted(CAMERA_ACC_CAR | SDGM_CAR):
      cases += [(candidate, False), (candidate, True)]

    for candidate, pedal in cases:
      assert gm_params(candidate, CAMERA_DATA_HEADER_MSG, pedal).to_dict() == gm_params(candidate, None, pedal).to_dict(), (candidate, pedal)


class TestGMRollingBack:
  def test_car_state(self):
    CS, _ = drive_volt(direction=2)

    assert not CS.standstill
    assert CS.vEgo == pytest.approx(-5., abs=0.02)

  def test_commands(self):
    _, forward = drive_volt(direction=1)
    _, backward = drive_volt(direction=2)

    assert backward == forward


class TestGMVoltASCM:
  @parameterized.expand([(7, 1, False), (8, 0, True)])
  def test_car_state(self, position, ecm_brake, pressed):
    # it sends no ECMAcceleratorPos or AEBCmd, and its ACCCruiseState is always 0
    CP = CarInterface.get_non_essential_params(CAR.CHEVROLET_VOLT_ASCM)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    can = [(address, 0, bytes(length), CanBus.POWERTRAIN) for address, length in VOLT_ASCM_MESSAGES.items()]
    can += [(address, 0, bytes(length), CanBus.CAMERA) for address, length in ASCM_MESSAGES.items()]
    can += [packer.make_can_msg("EBCMBrakePedalPosition", CanBus.POWERTRAIN, {"BrakePedalPosition": position}),
            packer.make_can_msg("ECMEngineStatus", CanBus.POWERTRAIN, {"BrakePressed": ecm_brake})]
    for _ in range(5):
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.brakePressed == pressed
    assert CS.canValid
    assert not CS.cruiseState.nonAdaptive
    assert ("belowEngageSpeed" in [event.name for event in CS.events]) != pressed

  @parameterized.expand([
    (ASCM_MESSAGES, CAR.CHEVROLET_VOLT_ASCM),
    (ASCM_MESSAGES | {0x180: 8}, CAR.CHEVROLET_VOLT),
    ({0x180: 8}, CAR.CHEVROLET_VOLT),  # OBD-II harness, chassis bus
    ({0x180: 4, 0x320: 6}, CAR.CHEVROLET_VOLT),  # camera harness
    ({}, CAR.CHEVROLET_VOLT),
  ])
  def test_harness(self, camera_bus, car_model):
    fingerprint = gen_empty_fingerprint()
    fingerprint[CanBus.CAMERA] = camera_bus

    assert CarInterface.get_params(CAR.CHEVROLET_VOLT, fingerprint, [], experimental_long=False, docs=False).carFingerprint == car_model

  def test_recognized(self):
    can = messaging.new_message("can", 0)
    can.can = [log.CanData.new_message(address=address, dat=bytes(length), src=src) for address, length in VOLT_ASCM_MESSAGES.items()
               for src in (CanBus.POWERTRAIN, CanBus.CAMERA)]
    candidate, fingerprint = car_helpers.can_fingerprint(lambda: can)
    assert candidate == CAR.CHEVROLET_VOLT

    for release in (False, True):
      Params().put_bool("IsReleaseBranch", release)
      CP = CarInterface.get_params(candidate, fingerprint, [], experimental_long=True, docs=False)

      assert CP.carFingerprint == CAR.CHEVROLET_VOLT_ASCM
      assert CP.dashcamOnly == release
      assert CP.safetyConfigs[0].safetyParam & GMSafetyFlags.NO_ACCELERATOR_POS
      assert not CP.openpilotLongitudinalControl


class TestGMVolt2019:
  def test_regen_paddle(self):
    CP = gm_params(CAR.CHEVROLET_VOLT_2019)
    CI = CarInterface(CP, CarController, CarState)
    packer = CANPacker(DBC[CP.carFingerprint]["pt"])

    can = [packer.make_can_msg("EBCMRegenPaddle", CanBus.POWERTRAIN, {"RegenPaddle": 2})]
    CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CP.safetyConfigs[0].safetyParam == GMSafetyFlags.EV.value | Panda.FLAG_GM_HW_CAM
    assert CS.regenBraking


class TestGMYukon:
  def test_car_state(self):
    # it sends no ASCMActiveCruiseControlStatus
    CP = CarInterface.get_non_essential_params(CAR.GMC_YUKON)
    CI = CarInterface(CP, CarController, CarState)

    can = [(address, 0, bytes(length), src) for address, length in FINGERPRINTS[CAR.GMC_YUKON][0].items() for src in (CanBus.POWERTRAIN, CanBus.CAMERA)]
    for _ in range(5):
      CS = CI.update(car.CarControl.new_message(), [can_list_to_can_capnp(can)])

    assert CS.canValid

  @parameterized.expand([(False,), (True,)])
  def test_dashcam(self, release):
    Params().put_bool("IsReleaseBranch", release)
    CP = CarInterface.get_params(CAR.GMC_YUKON, gen_empty_fingerprint(), [], experimental_long=True, docs=False)

    assert CP.dashcamOnly == release
    assert not CP.openpilotLongitudinalControl
