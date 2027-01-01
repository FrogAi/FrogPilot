from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.athena.registration import UNREGISTERED_DONGLE_ID
from openpilot.system.ubloxd import pigeond


class TestPigeond(OpenpilotTestCase):
  def test_refused_device(self, mocker):
    Params().put("DongleId", UNREGISTERED_DONGLE_ID, block=True)

    mocker.patch.object(pigeond, "Api")

    with self.assertRaises(RuntimeError):
      pigeond.get_assistnow_messages()
