#!/usr/bin/env python3
import unittest

from opendbc.can.parser import CANParser
from opendbc.can.packer import CANPacker
from opendbc.can.tests.test_packer_parser import can_list_to_can_capnp

# OPGM variables
# GAS_SENSOR from a real comma pedal, on an Acura RDX in commaCarSegments
PEDAL_FRAMES = [
  bytes.fromhex("01eb03d857c0"),
  bytes.fromhex("01ea03d858f8"),
  bytes.fromhex("01eb03d95900"),
  bytes.fromhex("01ea03d85a41"),
  bytes.fromhex("01ea03d85bf7"),
  bytes.fromhex("01ea03d85c5f"),
  bytes.fromhex("01ea03d75db0"),
  bytes.fromhex("01e903d75ea2"),
]


class TestCanChecksums(unittest.TestCase):

  def test_honda_checksum(self):
    """Test checksums for Honda standard and extended CAN ids"""
    dbc_file = "honda_accord_2018_can_generated"
    msgs = [("LKAS_HUD", 0), ("LKAS_HUD_A", 0)]
    parser = CANParser(dbc_file, msgs, 0)
    packer = CANPacker(dbc_file)

    values = {
      'SET_ME_X41': 0x41,
      'STEERING_REQUIRED': 1,
      'SOLID_LANES': 1,
      'BEEP': 0,
    }

    # known correct checksums according to the above values
    checksum_std = [11, 10, 9, 8]
    checksum_ext = [4, 3, 2, 1]

    for std, ext in zip(checksum_std, checksum_ext):
      msgs = [
        packer.make_can_msg("LKAS_HUD", 0, values),
        packer.make_can_msg("LKAS_HUD_A", 0, values),
      ]
      can_strings = [can_list_to_can_capnp(msgs), ]
      parser.update_strings(can_strings)

      self.assertEqual(parser.vl['LKAS_HUD']['CHECKSUM'], std)
      self.assertEqual(parser.vl['LKAS_HUD_A']['CHECKSUM'], ext)

  def test_hyundai_can_canfd_blended_checksum(self):
    parser = CANParser("hyundai_palisade_2023_generated", [("LFAHDA_MFC", 0), ("LKAS11", 0)], 0)
    packer = CANPacker("hyundai_palisade_2023_generated")

    # what these cars' cameras send
    for message, address, checksum, frame in (
      ("LFAHDA_MFC", 0x485, "_CHECKSUM", "3f10020000000000"),
      ("LKAS11", 0x340, "CF_Lkas_Chksum", "ec00bccbe2880000"),
    ):
      parser.update_strings([can_list_to_can_capnp([[address, 0, bytes.fromhex(frame), 0]])])
      values = {name: value for name, value in parser.vl[message].items() if name != checksum}

      self.assertEqual(packer.make_can_msg(message, 0, values)[2].hex(), frame)

  def test_psa_checksum(self):
    parser = CANParser("psa_aee2010_r3", [("LANE_KEEP_ASSIST", 0)], 0)

    # from a real Peugeot 508
    parser.update_strings([can_list_to_can_capnp([[0x3F2, 0, bytes.fromhex("40d40000080005be"), 0]])])

    self.assertEqual(len(parser.vl_all["LANE_KEEP_ASSIST"]["CHECKSUM"]), 1)

  def test_tesla_hw1_checksum(self):
    parser = CANParser("tesla_can", [("MCU_chassisControl", 0)], 0)

    # from a real Model S HW1, whose checksums differ from Model 3/Y's
    parser.update_strings([can_list_to_can_capnp([[0x218, 0, bytes.fromhex("a044512400c4016e"), 0]])])

    self.assertEqual(len(parser.vl_all["MCU_chassisControl"]["MCU_chassisControlCounter"]), 1)

  # OPGM variables
  def test_pedal_bad_checksum(self):
    parser = CANParser("gm_global_a_powertrain_generated", [("GAS_SENSOR", 0)], 0)

    parser.update_strings([can_list_to_can_capnp([[0x201, 0, frame[:-1] + bytes([frame[-1] ^ 0xFF]), 0] for frame in PEDAL_FRAMES])])

    assert len(parser.vl_all["GAS_SENSOR"]["INTERCEPTOR_GAS"]) == 0

  def test_pedal_checksum(self):
    parser = CANParser("gm_global_a_powertrain_generated", [("GAS_SENSOR", 0)], 0)
    packer = CANPacker("gm_global_a_powertrain_generated")

    for frame in PEDAL_FRAMES:
      parser.update_strings([can_list_to_can_capnp([[0x201, 0, frame, 0]])])
      values = {name: value for name, value in parser.vl["GAS_SENSOR"].items() if name != "CHECKSUM_PEDAL"}

      assert packer.make_can_msg("GAS_SENSOR", 0, values)[2] == frame

  def test_pedal_counter(self):
    parser = CANParser("gm_global_a_powertrain_generated", [("GAS_SENSOR", 0)], 0)

    parser.update_strings([can_list_to_can_capnp([[0x201, 0, PEDAL_FRAMES[0], 0]] * 10)])

    assert len(parser.vl_all["GAS_SENSOR"]["INTERCEPTOR_GAS"]) < 10

  def test_pedal_scale(self):
    parser = CANParser("gm_global_a_powertrain_generated", [("GAS_SENSOR", 0)], 0)

    parser.update_strings([can_list_to_can_capnp([[0x201, 0, PEDAL_FRAMES[0], 0]])])

    assert parser.vl["GAS_SENSOR"]["INTERCEPTOR_GAS"] == 0x01eb
    assert parser.vl["GAS_SENSOR"]["INTERCEPTOR_GAS2"] == 0x03d8


if __name__ == "__main__":
  unittest.main()
