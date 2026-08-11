""" AUTO-FORMATTED USING opendbc/car/debug/format_fingerprints.py, EDIT STRUCTURE THERE."""
from opendbc.car.structs import CarParams
from opendbc.car.byd.values import CAR

Ecu = CarParams.Ecu

FW_VERSIONS = {
  CAR.BYD_ATTO_3: {
    (Ecu.fwdCamera, 0x704, None): [
      b'\x9c\xa8\x18\x05\x19\x00',
      b'\x9c\xad\x19\x06\x04\x00',
    ],
    (Ecu.abs, 0x782, None): [
      b'\x9cP\x17\x0c\x1b\x01',
      b'\x9cV\x19\x04\n\x01',
    ],
    (Ecu.eps, 0x783, None): [
      b'\x9c@\x17\x0c\x06\x00',
      b'\x9cI\x17\x06\x1e\x00',
    ],
    (Ecu.engine, 0x7e0, None): [
      b'uS\x18\x04\x14#',
      b'ug\x18\x04\x147',
      b'uq\x18\x0c\nA',
    ],
    (Ecu.srs, 0x7f1, None): [
      b'\x9cE\x18\x01\x1a\x01',
    ],
    (Ecu.fwdRadar, 0x7f2, None): [
      b'\x9c\xa4\x16\x02\x19\x01',
    ],
  },
}
