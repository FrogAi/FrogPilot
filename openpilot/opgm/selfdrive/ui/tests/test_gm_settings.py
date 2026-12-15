import os
import signal

os.environ["RAYLIB_BACKEND"] = "headless"

from unittest import mock

from opendbc.car.gm.values import CAR
from opendbc.car.honda.values import CAR as HONDA
from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import developer, toggles
from openpilot.selfdrive.ui.ui_state import UIState
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr

from openpilot.opgm.selfdrive.car.tests.test_gm_cruise import gm_params

INITIAL_MAX_SPEED_CASES = [(CAR.CHEVROLET_BOLT_CC, True, True), (CAR.CHEVROLET_BOLT_CC, True, False), (HONDA.HONDA_CIVIC, False, True),
                           (HONDA.HONDA_CIVIC, True, True)]


def new_ui_state(mocker):
  mocker.patch.object(UIState, "_instance", None)

  return UIState()


class WindowTestCase(OpenpilotTestCase):
  @classmethod
  def setUpClass(cls):
    super().setUpClass()

    # init_window's signal handlers would outlive the test and slow down later ones that stop a process
    with mock.patch.object(signal, "signal"):
      gui_app.init_window("test")

  @classmethod
  def tearDownClass(cls):
    gui_app.close()
    super().tearDownClass()


class TestGMSettings(WindowTestCase):
  def test_alpha_longitudinal_description(self, mocker):
    mocker.patch.object(developer, "ui_state", new_ui_state(mocker))

    layout = developer.DeveloperLayout()

    Params().put("CarParamsPersistent", gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True).to_bytes(), block=True)
    layout.show_event()

    assert layout._alpha_long_toggle.description == tr(developer.CC_LONG_ALPHA_LONGITUDINAL_DESCRIPTION)

  def test_initial_max_speed(self, mocker):
    state = new_ui_state(mocker)

    mocker.patch.object(toggles, "ui_state", state)

    layout = toggles.TogglesLayout()

    shown = []
    for candidate, pcm_cruise, has_longitudinal_control in INITIAL_MAX_SPEED_CASES:
      state.CP = car.CarParams.new_message(alphaLongitudinalAvailable=True, carFingerprint=candidate, pcmCruise=pcm_cruise)
      state.has_longitudinal_control = has_longitudinal_control

      shown.append(layout._initial_cruise_speed.is_visible)

    assert shown == [True, False, True, False]

  def test_maneuver_mode(self, mocker):
    params = Params()

    mocker.patch.object(developer, "ui_state", new_ui_state(mocker))

    layout = developer.DeveloperLayout()

    enabled = []
    for pedal in (False, True):
      params.put_bool("AlphaLongitudinalEnabled", True, block=True)
      params.put("CarParamsPersistent", gm_params(CAR.CHEVROLET_BOLT_CC, alpha_long=True, pedal=pedal).to_bytes(), block=True)
      layout.show_event()

      enabled.append(layout._long_maneuver_toggle.action_item.enabled)

    assert enabled == [False, True]
