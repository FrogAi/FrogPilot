import asyncio
import pytest

from aiohttp import web

from openpilot.common.params import Params

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.system.the_pond import utilities, vehicle


def reset_calibration(mocker, started):
  the_pond = mocker.MagicMock(params=Params())
  the_pond.sm["controlsState"].enabled = False
  the_pond.sm["deviceState"].started = started
  the_pond.sm["frogpilotCarState"].alwaysOnLateralEnabled = False

  for key in frogpilot_variables.CALIBRATION_KEYS:
    the_pond.params.put(key, b"saved")

  asyncio.run(vehicle.reset_calibration(mocker.Mock(app={utilities.THE_POND: the_pond})))


def test_calibration_kept_while_car_is_on(mocker):
  with pytest.raises(web.HTTPConflict) as error:
    reset_calibration(mocker, True)

  assert error.value.text == "car_on"
  assert all(Params().get(key) for key in frogpilot_variables.CALIBRATION_KEYS)


def test_calibration_resets_while_car_is_off(mocker):
  reset_calibration(mocker, False)

  assert not any(Params().get(key) for key in frogpilot_variables.CALIBRATION_KEYS)
