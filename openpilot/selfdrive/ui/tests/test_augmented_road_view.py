import os

os.environ["RAYLIB_BACKEND"] = "headless"

from opendbc.car.chrysler.values import NEWER_EPS_ARMING_SPEED
from opendbc.car.structs import car
from openpilot.cereal import custom
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.onroad import augmented_road_view
from openpilot.selfdrive.ui.onroad.augmented_road_view import BORDER_COLORS, AugmentedRoadView
from openpilot.selfdrive.ui.ui_state import UIStatus, ui_state


class TestAugmentedRoadView(OpenpilotTestCase):
  def test_border_color(self, mocker):
    rl = mocker.patch.object(augmented_road_view, "rl")
    mocker.patch.object(ui_state, "status")

    for case, status, min_steer_speed, v_ego, lat_active, expected in (("disengaged", UIStatus.DISENGAGED, 3., 0., False, UIStatus.DISENGAGED),
                                                                       ("fast enough to steer", UIStatus.ENGAGED, 3., 3.1, True, UIStatus.ENGAGED),
                                                                       ("steering fault or first frame", UIStatus.ENGAGED, 3., 3.1, False, UIStatus.ENGAGED),
                                                                       ("too slow to steer", UIStatus.ENGAGED, 3., 3., False, UIStatus.OVERRIDE),
                                                                       ("at the minimum, steering", UIStatus.ENGAGED, 3., 3., True, UIStatus.ENGAGED),
                                                                       ("overriding", UIStatus.OVERRIDE, 3., 3.1, True, UIStatus.OVERRIDE),
                                                                       ("overriding, too slow", UIStatus.OVERRIDE, 3., 3., False, UIStatus.OVERRIDE),
                                                                       ("stopped, no minimum", UIStatus.ENGAGED, 0., 0., False, UIStatus.ENGAGED),
                                                                       ("stopped, Volkswagen", UIStatus.ENGAGED, 0.4, 0., False, UIStatus.ENGAGED)):
      ui_state.status = status
      mocker.patch.object(ui_state, "sm", {
        "carControl": car.CarControl.new_message(latActive=lat_active),
        "carParams": car.CarParams.new_message(minSteerSpeed=min_steer_speed),
        "carState": car.CarState.new_message(vEgo=v_ego),

        # RealFast variables
        "realfastCarState": custom.RealFastCarState.new_message(),
      })

      AugmentedRoadView._draw_border(mocker.Mock(), mocker.MagicMock())

      assert rl.draw_rectangle_rounded_lines_ex.call_args.args[-1] is BORDER_COLORS[expected], case
      # the rest of the screen still sees openpilot as engaged
      assert ui_state.status == status, case

  # RealFast variables
  def test_border_color_ram_1500(self, mocker):
    rl = mocker.patch.object(augmented_road_view, "rl")
    mocker.patch.object(ui_state, "status")

    ui_state.status = UIStatus.ENGAGED

    for case, min_steer_speed, v_ego in (("not armed yet", NEWER_EPS_ARMING_SPEED, 10.), ("lets go above its slowest speed", 2.7, 3.9)):
      mocker.patch.object(ui_state, "sm", {
        "carControl": car.CarControl.new_message(),
        "carParams": car.CarParams.new_message(),
        "carState": car.CarState.new_message(vEgo=v_ego),
        "realfastCarState": custom.RealFastCarState.new_message(minSteerSpeed=min_steer_speed, steeringAvailable=False),
      })

      AugmentedRoadView._draw_border(mocker.Mock(), mocker.MagicMock())

      assert rl.draw_rectangle_rounded_lines_ex.call_args.args[-1] is BORDER_COLORS[UIStatus.OVERRIDE], case
