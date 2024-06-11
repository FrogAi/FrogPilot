from openpilot.common.params import ParamKeyType, Params
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.car.gm.values import CAR as GM, GMFlags
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.controls.controlsd import Controls

from openpilot.opgm.selfdrive.controls.tests.test_gm_cruise import gm_params


def start_controls(CP):
  CarInterfaceClass, CarController, CarState = interfaces[CP.carFingerprint]

  Controls(CI=CarInterfaceClass(CP, CarController, CarState))


class TestGMPedalNotice:
  def test_other_brand(self):
    CP = interfaces[TOYOTA.TOYOTA_RAV4][0].get_non_essential_params(TOYOTA.TOYOTA_RAV4)
    CP.flags |= GMFlags.PEDAL_LONG.value

    start_controls(CP)

    assert Params().get("Offroad_PedalLong") is None

  def test_pedal_notice(self):
    params = Params()

    for pedal, passive, dismissed, shown in ((True, False, False, True), (False, False, False, False), (True, True, False, False), (True, False, True, False)):
      params.put_bool("PedalLongNoticeDismissed", dismissed)

      CP = gm_params(GM.CHEVROLET_BOLT_CC, experimental_long=True, pedal=pedal)
      CP.passive = passive

      start_controls(CP)

      params.clear_all(ParamKeyType.CLEAR_ON_MANAGER_START)

      assert (params.get("Offroad_PedalLong") is not None) == shown, (pedal, passive, dismissed)
      assert params.get_bool("PedalLongNoticeDismissed") == dismissed, (pedal, passive, dismissed)
