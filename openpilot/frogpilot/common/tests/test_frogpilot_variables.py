import hashlib

from pathlib import Path

from opendbc.car.structs import car
from opendbc.car.subaru.values import SubaruFlags
from openpilot.common.hardware import HARDWARE
from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.modeld.helpers import MODELS_DIR

from openpilot.frogpilot.common import frogpilot_variables

KEY = "InitialCruiseSpeedKph"
OUTER_SWITCH_KEY = "DisengageOnAccelerator"
SWITCH_KEY = "IsLdwEnabled"

DEFAULT = 40
SAVED = 60
STOCK = 0


def is_gm(CP):
  return CP.brand == "gm"


def switch_setting(parent):
  return {
    "cars": None,
    "parent": parent,
    "stock_value": False,
    "tuning_level": frogpilot_variables.TUNING_LEVELS["MINIMAL"],
  }


class TestCustomThemes(OpenpilotTestCase):
  def test_comma_four(self, mocker):
    params = Params()

    mocker.patch.object(HARDWARE, "get_device_type", return_value="mici")

    for saved in (False, True):
      params.put_bool("CustomThemes", saved, block=True)

      assert frogpilot_variables.compute_toggles(params)["custom_themes"] == saved, saved


class TestDoorLocks(OpenpilotTestCase):
  def test_cars(self):
    params = Params()

    # How older versions saved it
    Path(params.get_param_path("LockDoorsTimer")).write_text("60.000000")

    for brand, dashcam, transmission, saved, lock_doors, lock_doors_timer, unlock_doors in (
      ("honda", False, "automatic", True, False, 0, False),
      ("toyota", False, "automatic", False, False, 60, True),
      ("toyota", False, "automatic", True, True, 60, True),
      ("toyota", False, "manual", True, False, 60, False),
      ("toyota", True, "automatic", True, False, 0, False),
    ):
      params.put("CarParams", car.CarParams.new_message(brand=brand, dashcamOnly=dashcam, transmissionType=transmission).to_bytes(), block=True)
      params.put_bool("LockDoors", saved, block=True)

      toggles = frogpilot_variables.compute_toggles(params)

      assert (toggles["lock_doors"], toggles["lock_doors_timer"], toggles["unlock_doors"]) == (lock_doors, lock_doors_timer, unlock_doors), \
             (brand, dashcam, transmission, saved)


class TestFrogPilotVariables(OpenpilotTestCase):
  def test_default_model(self):
    model_hash = hashlib.sha256((MODELS_DIR / "driving_supercombo.onnx").read_bytes()).hexdigest()

    assert model_hash == "962396e7909556af6a9c7bfb7ad6db01a8d2c8da0760379eb71efda004cb3548", "New driving model: update DEFAULT_MODEL_NAME and this checksum"

  def test_level_in_force(self):
    params = Params()
    params.put("TuningLevel", frogpilot_variables.TUNING_LEVELS["MINIMAL"], block=True)

    for picked, tuning_level in ((False, "ADVANCED"), (True, "MINIMAL")):
      params.put_bool("TuningLevelConfirmed", picked, block=True)

      assert frogpilot_variables.compute_toggles(params)["tuning_level"] == frogpilot_variables.TUNING_LEVELS[tuning_level], picked

  def test_setting(self, mocker):
    params = Params()
    params.put(KEY, SAVED, block=True)
    params.put_bool("TuningLevelConfirmed", True, block=True)

    for case, cars, last_brand, brand, tuning_level, switch_off, value, applies in (
      ("switch off", None, None, None, "STANDARD", SWITCH_KEY, STOCK, True),
      ("switch off, level below", None, None, None, "MINIMAL", SWITCH_KEY, STOCK, False),
      ("outer switch off", None, None, None, "STANDARD", OUTER_SWITCH_KEY, STOCK, True),
      ("level equal", None, None, None, "STANDARD", None, SAVED, True),
      ("level below", None, None, None, "MINIMAL", None, DEFAULT, False),
      ("another car", is_gm, "gm", "honda", "STANDARD", None, STOCK, False),
      ("another car, level below", is_gm, "gm", "honda", "MINIMAL", None, STOCK, False),
      ("last drive's car", is_gm, "gm", None, "STANDARD", None, SAVED, True),
      ("no car", is_gm, None, None, "STANDARD", None, STOCK, False),
    ):
      mocker.patch.object(frogpilot_variables, "SETTINGS", {
        **frogpilot_variables.SETTINGS,
        KEY: {
          "cars": cars,
          "parent": SWITCH_KEY,
          "stock_value": STOCK,
          "tuning_level": frogpilot_variables.TUNING_LEVELS["STANDARD"],
        },
        OUTER_SWITCH_KEY: switch_setting(None),
        SWITCH_KEY: switch_setting(OUTER_SWITCH_KEY),
      })

      for key in (OUTER_SWITCH_KEY, SWITCH_KEY):
        params.put_bool(key, key != switch_off, block=True)

      params.put("TuningLevel", frogpilot_variables.TUNING_LEVELS[tuning_level], block=True)

      for key, saved_brand in (("CarParams", brand), ("CarParamsPersistent", last_brand)):
        params.remove(key)

        if saved_brand is not None:
          params.put(key, car.CarParams.new_message(brand=saved_brand).to_bytes(), block=True)

      assert frogpilot_variables.FrogPilotSettings(params).get_value(KEY) == value, case
      assert {KEY: applies, OUTER_SWITCH_KEY: True, SWITCH_KEY: True}.items() <= frogpilot_variables.compute_toggles(params)["applies"].items(), case


class TestPickedCar(OpenpilotTestCase):
  def test_cars(self):
    params = Params()
    params.put("TuningLevel", frogpilot_variables.TUNING_LEVELS["MINIMAL"], block=True)
    params.put_bool("TuningLevelConfirmed", True, block=True)

    for brand, source, applies in (("honda", "fixed", True), ("honda", "fw", False), ("mock", "can", True)):
      params.put("CarParams", car.CarParams.new_message(brand=brand, fingerprintSource=source).to_bytes(), block=True)

      assert frogpilot_variables.compute_toggles(params)["applies"]["PickedCar"] == applies, (brand, source)


class TestReverseCruise(OpenpilotTestCase):
  def test_cars(self):
    params = Params()
    params.put_bool("ReverseCruise", True, block=True)

    for brand, openpilot_long, reverse_cruise_increase in (("honda", True, False), ("toyota", False, False), ("toyota", True, True)):
      params.put("CarParams", car.CarParams.new_message(brand=brand, openpilotLongitudinalControl=openpilot_long).to_bytes(), block=True)

      assert frogpilot_variables.compute_toggles(params)["reverse_cruise_increase"] == reverse_cruise_increase, (brand, openpilot_long)


class TestShareData(OpenpilotTestCase):
  def test_branches(self):
    page_closed = ["TuningLevel", frogpilot_variables.SHARE_DATA_NOTICE_NAME]

    params = Params()

    for answer in (None, False, True):
      if answer is not None:
        params.put_bool("ShareFrogPilotData", answer, block=True)

      for branch, seen_descriptions, shared in (
        ("FrogPilot-Staging", page_closed, answer),
        ("FrogPilot-Testing", ["TuningLevel"], answer),
        ("FrogPilot-Testing", page_closed, True),
        ("FrogPilot-Testing-2", page_closed, answer),
      ):
        params.put("GitBranch", branch, block=True)
        params.put("SeenDescriptions", seen_descriptions, block=True)

        assert frogpilot_variables.compute_toggles(params)["share_frogpilot_data"] is shared, (answer, branch, seen_descriptions)


class TestStartingLevel(OpenpilotTestCase):
  def test_changed_setting(self, mocker):
    params = Params()

    for level in ("STANDARD", "ADVANCED"):
      mocker.patch.object(frogpilot_variables, "SETTINGS", {
        **frogpilot_variables.SETTINGS,
        KEY: {
          "tuning_level": frogpilot_variables.TUNING_LEVELS[level],
        },
      })

      for value, starting_level in ((DEFAULT, "MINIMAL"), (SAVED, level)):
        params.put(KEY, value, block=True)

        assert frogpilot_variables.get_starting_level(params) == starting_level, (level, value)

  def test_hours(self):
    params = Params()

    for frogpilot_seconds, openpilot_minutes, level in (
      (None, None, "MINIMAL"),
      (50 * 60 * 60 - 1, 100 * 60 - 1, "MINIMAL"),
      (50 * 60 * 60 - 1, 100 * 60, "STANDARD"),
      (50 * 60 * 60, 100 * 60 - 1, "STANDARD"),
      (100 * 60 * 60 - 1, 100 * 60 - 1, "STANDARD"),
      (100 * 60 * 60, 100 * 60 - 1, "ADVANCED"),
    ):
      if frogpilot_seconds is not None:
        params.put("ApiCache_DriveStats", {"all": {"minutes": openpilot_minutes}}, block=True)
        params.put("FrogPilotStats", {"FrogPilotSeconds": frogpilot_seconds}, block=True)

      assert frogpilot_variables.get_starting_level(params) == level, (frogpilot_seconds, openpilot_minutes)


class TestSubaruSNG(OpenpilotTestCase):
  def test_cars(self):
    params = Params()

    for brand, flags, saved, subaru_sng in (
      ("honda", SubaruFlags.SNG.value, True, False),
      ("subaru", 0, True, False),
      ("subaru", SubaruFlags.SNG.value, False, False),
      ("subaru", SubaruFlags.SNG.value, True, True),
    ):
      params.put("CarParams", car.CarParams.new_message(brand=brand, flags=flags).to_bytes(), block=True)
      params.put_bool("SubaruSNG", saved, block=True)

      assert frogpilot_variables.compute_toggles(params)["subaru_sng"] == subaru_sng, (brand, flags, saved)
