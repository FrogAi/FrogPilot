from unittest.mock import MagicMock

import openpilot.cereal.messaging as messaging
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings.device import DeviceLayout


class TestCalibrationDescription(OpenpilotTestCase):
  def test_torque_percent(self):
    params = Params()
    layout = MagicMock(_params=params)

    # older versions saved their points without a percent
    for points, percent, shown in ((0, 0, "0%"), (2000, 0, None), (2000, 50, "50%")):
      msg = messaging.new_message("lateralTorqueParameters")
      msg.lateralTorqueParameters = {"calPerc": percent, "totalBucketPoints": points, "useParams": True}
      params.put("LiveTorqueParameters", msg.to_bytes(), block=True)

      DeviceLayout._update_calib_description(layout)

      desc = layout._reset_calib_btn.set_description.call_args.args[0]
      if shown is None:
        assert "torque" not in desc, (points, percent)
      else:
        assert f"Steering torque response calibration is {shown} complete." in desc, (points, percent)
