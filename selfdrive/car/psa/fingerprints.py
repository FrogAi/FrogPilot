from cereal import car
from openpilot.selfdrive.car.psa.values import CAR

Ecu = car.CarParams.Ecu

FW_VERSIONS = {
  CAR.PSA_PEUGEOT_508: {
    (Ecu.abs, 0x6ad, None): [
      b'085135702688200218',
      b'369042321125160806',
    ],
  },
}
