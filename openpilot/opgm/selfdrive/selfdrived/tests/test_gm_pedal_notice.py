from opendbc.car.gm.values import CAR
from openpilot.common.params import ParamKeyFlag, Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params


class TestGMPedalNotice(OpenpilotTestCase):
  def test_pedal_notice(self):
    params = Params()

    for pedal, passive, dismissed, shown in ((True, False, False, True), (False, False, False, False), (True, True, False, False), (True, False, True, False)):
      params.put_bool("PedalLongNoticeDismissed", dismissed, block=True)

      CP = gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True, pedal=pedal)
      CP.passive = passive

      SelfdriveD(CP)

      params.clear_all(ParamKeyFlag.CLEAR_ON_MANAGER_START)

      assert (params.get("Offroad_PedalLong") is not None) == shown, (pedal, passive, dismissed)
      assert params.get_bool("PedalLongNoticeDismissed") == dismissed, (pedal, passive, dismissed)
