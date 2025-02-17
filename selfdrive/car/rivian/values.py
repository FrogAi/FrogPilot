from enum import IntFlag
from cereal import car
from openpilot.selfdrive.car import CarSpecs, PlatformConfig, Platforms, dbc_dict
from openpilot.selfdrive.car.docs_definitions import CarDocs
from openpilot.selfdrive.car.fw_query_definitions import FwQueryConfig

Ecu = car.CarParams.Ecu


class CAR(Platforms):
  RIVIAN_R1S = PlatformConfig(
    [CarDocs("Rivian R1S 2022-24", "All")],
    CarSpecs(mass=3206., wheelbase=3.08, steerRatio=15.2),
    dbc_dict('rivian_can', None),
  )

# TODO: Placeholder ↓
FW_QUERY_CONFIG = FwQueryConfig(
  requests=[
  ]
)

GEAR_MAP = [
  car.CarState.GearShifter.unknown,
  car.CarState.GearShifter.park,
  car.CarState.GearShifter.reverse,
  car.CarState.GearShifter.neutral,
  car.CarState.GearShifter.drive,
]


class CarControllerParams:
  STEER_MAX = 350
  STEER_DELTA_UP = 8  # torque increase per refresh
  STEER_DELTA_DOWN = 8  # torque decrease per refresh
  STEER_DRIVER_ALLOWANCE = 15  # allowed driver torque before start limiting
  STEER_DRIVER_MULTIPLIER = 1  # weight driver torque
  STEER_DRIVER_FACTOR = 1

  ACCEL_MIN = -3.48  # m/s^2
  ACCEL_MAX = 2.0  # m/s^2

class RivianFlags(IntFlag):
  FLAG_RIVIAN_LONG_CONTROL = 1


DBC = CAR.create_dbc_map()
