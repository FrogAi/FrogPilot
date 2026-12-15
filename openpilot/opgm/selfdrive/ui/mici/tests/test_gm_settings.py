import os

os.environ["RAYLIB_BACKEND"] = "headless"

from opendbc.car.gm.values import CAR
from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.selfdrive.ui.mici.layouts.settings import developer, driving
from openpilot.selfdrive.ui.mici.widgets.button import GreyBigButton
from openpilot.selfdrive.ui.mici.widgets.dialog import BigConfirmationCircleButton
from openpilot.system.ui.lib.application import gui_app

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params
from openpilot.opgm.selfdrive.ui.tests.test_gm_settings import INITIAL_MAX_SPEED_CASES, WindowTestCase, new_ui_state


class TestGMSettingsMici(WindowTestCase):
  def test_cards(self, mocker):
    Params().put("CarParamsPersistent", gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True).to_bytes(), block=True)

    state = new_ui_state(mocker)
    state.update_params()
    mocker.patch.object(developer, "ui_state", state)

    page = developer.AlphaLongConfirmPage(lambda: None)

    assert isinstance(page._scroller._items[-1], BigConfirmationCircleButton)
    assert [item.value for item in page._scroller._items if isinstance(item, GreyBigButton)][1:] == developer.CC_LONG_ALPHA_LONGITUDINAL_CARDS

  def test_initial_max_speed(self, mocker):
    state = new_ui_state(mocker)

    mocker.patch.object(driving, "ui_state", state)

    layout = driving.DrivingLayoutMici()

    shown = []
    for candidate, pcm_cruise, has_longitudinal_control in INITIAL_MAX_SPEED_CASES:
      state.CP = car.CarParams.new_message(alphaLongitudinalAvailable=True, carFingerprint=candidate, pcmCruise=pcm_cruise)
      state.has_longitudinal_control = has_longitudinal_control

      shown.append(layout._initial_cruise_speed.is_visible)

    assert shown == [True, False, True, False]

  def test_long_press(self, mocker):
    state = new_ui_state(mocker)

    mocker.patch.object(developer, "ui_state", state)
    push_widget = mocker.patch.object(gui_app, "push_widget")

    layout = developer.DeveloperLayoutMici()

    Params().put("CarParamsPersistent", gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True).to_bytes(), block=True)
    state.update_params()

    long_press = layout._alpha_long_toggle._long_press_callback

    assert long_press is not None

    long_press()

    assert [card.value for card in push_widget.call_args.args[0]._scroller._items[1:]] == developer.CC_LONG_ALPHA_LONGITUDINAL_CARDS

  def test_maneuver_mode(self, mocker):
    params = Params()

    mocker.patch.object(developer, "ui_state", new_ui_state(mocker))

    layout = developer.DeveloperLayoutMici()

    enabled = []
    for pedal in (False, True):
      params.put_bool("AlphaLongitudinalEnabled", True, block=True)
      params.put("CarParamsPersistent", gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True, pedal=pedal).to_bytes(), block=True)
      layout._update_toggles()

      enabled.append(layout._long_maneuver_toggle.enabled)

    assert enabled == [False, True]
