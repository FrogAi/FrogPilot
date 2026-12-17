import types

import cereal.messaging as messaging

from opendbc.car import gen_empty_fingerprint
from opendbc.car.car_helpers import interfaces
from opendbc.car.mock.values import CAR as MOCK
from openpilot.common.params import Params
from openpilot.selfdrive.car.card import Car


def test_unrecognized_car():
  Params().put_bool("OpenpilotEnabledToggle", True)

  CarInterface = interfaces[MOCK.MOCK]
  CP = CarInterface.get_non_essential_params(MOCK.MOCK)
  FPCP = CarInterface.get_frogpilot_params(MOCK.MOCK, gen_empty_fingerprint(), [], CP, types.SimpleNamespace())

  pm = messaging.PubMaster(["pandaStates"])
  car_process = Car(CarInterface(CP, FPCP), CarInterface.RadarInterface(CP))
  pm.send("pandaStates", messaging.new_message("pandaStates", 1))
  car_process.step()

  assert car_process.CP.passive
