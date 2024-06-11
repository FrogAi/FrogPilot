from cereal import car
from openpilot.common.params import Params
from openpilot.selfdrive.car.gm.values import CAR
from openpilot.selfdrive.car.subaru.values import SubaruFlags

from openpilot.frogpilot.common import frogpilot_stats, frogpilot_variables

KEY = "InitialCruiseSpeedKph"
OUTER_SWITCH_KEY = "DisengageOnAccelerator"
SWITCH_KEY = "IsLdwEnabled"

DEFAULT = 40
SAVED = 60
STOCK = 0


def is_gm(CP):
  return CP.carName == "gm"


def switch_setting(parent):
  return {
    "cars": None,
    "parent": parent,
    "stock_value": False,
    "tuning_level": frogpilot_variables.TUNING_LEVELS["MINIMAL"],
  }


class TestDoorLocks:
  def test_cars(self):
    params = Params()

    # How older versions saved it
    params.put("LockDoorsTimer", "60.000000")

    for brand, dashcam, transmission, saved, lock_doors, lock_doors_timer, unlock_doors in (
      ("honda", False, "automatic", True, False, 0, False),
      ("toyota", False, "automatic", False, False, 60, True),
      ("toyota", False, "automatic", True, True, 60, True),
      ("toyota", False, "manual", True, False, 60, False),
      ("toyota", True, "automatic", True, False, 0, False),
    ):
      params.put("CarParams", car.CarParams.new_message(carName=brand, dashcamOnly=dashcam, transmissionType=transmission).to_bytes())
      params.put_bool("LockDoors", saved)

      toggles = frogpilot_variables.compute_toggles(params)

      assert (toggles["lock_doors"], toggles["lock_doors_timer"], toggles["unlock_doors"]) == (lock_doors, lock_doors_timer, unlock_doors), \
             (brand, dashcam, transmission, saved)


class TestFrogPilotVariables:
  def test_changed_level(self, mocker):
    params = Params()

    mocker.patch.dict(frogpilot_variables.DEFAULTS, {
      KEY: (int, str(DEFAULT)),
    })
    mocker.patch.object(frogpilot_variables, "SETTINGS", {
      **frogpilot_variables.SETTINGS,
      KEY: {
        "cars": None,
        "parent": None,
        "stock_value": STOCK,
        "tuning_level": frogpilot_variables.TUNING_LEVELS["STANDARD"],
      },
    })

    for value, changed_level in ((DEFAULT, "MINIMAL"), (SAVED, "STANDARD")):
      params.put(KEY, str(value))

      assert frogpilot_variables.compute_toggles(params)["changed_level"] == frogpilot_variables.TUNING_LEVELS[changed_level], value

  def test_holds_one_speed(self):
    params = Params()

    for case, candidate, openpilot_long, holds_one_speed in (("ACC", CAR.CHEVROLET_BOLT_EUV, False, False),
                                                             ("openpilot controls the speed", CAR.CHEVROLET_BOLT_CC, True, False),
                                                             ("steering-only", CAR.CHEVROLET_EQUINOX_CC, False, True)):
      CP = car.CarParams.new_message(carFingerprint=candidate, openpilotLongitudinalControl=openpilot_long)
      params.put("CarParams", CP.to_bytes())

      assert frogpilot_variables.compute_toggles(params)["holds_one_speed"] == holds_one_speed, case

  def test_level_in_force(self):
    params = Params()
    params.put("TuningLevel", str(frogpilot_variables.TUNING_LEVELS["MINIMAL"]))

    for picked, tuning_level in ((False, "ADVANCED"), (True, "MINIMAL")):
      params.put_bool("TuningLevelConfirmed", picked)

      assert frogpilot_variables.compute_toggles(params)["tuning_level"] == frogpilot_variables.TUNING_LEVELS[tuning_level], picked

  def test_setting(self, mocker):
    params = Params()
    params.put(KEY, str(SAVED))
    params.put_bool("TuningLevelConfirmed", True)

    mocker.patch.dict(frogpilot_variables.DEFAULTS, {
      KEY: (int, str(DEFAULT)),
      OUTER_SWITCH_KEY: (bool, "0"),
      SWITCH_KEY: (bool, "0"),
    })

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
        params.put_bool(key, key != switch_off)

      params.put("TuningLevel", str(frogpilot_variables.TUNING_LEVELS[tuning_level]))

      for key, saved_brand in (("CarParams", brand), ("CarParamsPersistent", last_brand)):
        params.remove(key)

        if saved_brand is not None:
          params.put(key, car.CarParams.new_message(carName=saved_brand).to_bytes())

      assert frogpilot_variables.FrogPilotSettings(params).get_value(KEY) == value, case
      assert {KEY: applies, OUTER_SWITCH_KEY: True, SWITCH_KEY: True}.items() <= frogpilot_variables.compute_toggles(params)["applies"].items(), case

  def test_stats(self, mocker):
    mocker.patch.dict(frogpilot_stats.STATS, {
      "FirstKey": {
        "description": "About it",
        "kind": "time",
        "title": "First Title",
      },
      "HiddenKey": {},
      "SecondKey": {
        "kind": "count",
        "rows": {
          "Second Title": ["name"],
        },
      },
    }, clear=True)
    mocker.patch.object(frogpilot_stats, "STATS_GROUPS", {"Group": ["SecondKey", "FirstKey"]})

    assert frogpilot_variables.compute_toggles(Params())["stats"] == [
      {"heading": "Group"},
      {"key": "SecondKey", "kind": "count", "names": ["name"], "title": "Second Title"},
      {"description": "About it", "key": "FirstKey", "kind": "time", "names": [], "title": "First Title"},
    ]

  def test_stats_order(self):
    titles = [row.get("heading") or row["title"] for row in frogpilot_stats.get_rows()]
    assert titles == ["Distance and Time", "Distance Driven", "Distance Driven This Month", "Distance Driven in Reverse", "Drives", "Time Driven",
                      "Average Speed", "On the Road", "Full Stops", "Time Stopped", "Time With a Car Ahead", "Time With a Turn Signal On",
                      "Full Turns of the Steering Wheel", "Collision Alerts", "With openpilot", "Time openpilot Was Steering",
                      "Time openpilot Controlled the Speed", 'Time in "Experimental Mode"', "Favorite Set Speed",
                      'Time With "Aggressive" Personality', 'Time With "Relaxed" Personality', 'Time With "Standard" Personality', "Engagements",
                      "Disengagements", "Overrides", "Longest Distance Without an Override", "Time Driving Manually",
                      "Highest openpilot Acceleration"]

    grouped = [key for keys in frogpilot_stats.STATS_GROUPS.values() for key in keys]
    assert sorted(grouped) == sorted(key for key, stat in frogpilot_stats.STATS.items() if "kind" in stat)


class TestPickedCar:
  def test_cars(self):
    params = Params()
    params.put("TuningLevel", str(frogpilot_variables.TUNING_LEVELS["MINIMAL"]))
    params.put_bool("TuningLevelConfirmed", True)

    for brand, source, applies in (("honda", "fixed", True), ("honda", "fw", False), ("mock", "can", True)):
      params.put("CarParams", car.CarParams.new_message(carName=brand, fingerprintSource=source).to_bytes())

      assert frogpilot_variables.compute_toggles(params)["applies"]["PickedCar"] == applies, (brand, source)


class TestReverseCruise:
  def test_cars(self):
    params = Params()
    params.put_bool("ReverseCruise", True)

    for brand, openpilot_long, reverse_cruise_increase in (("honda", True, False), ("toyota", False, False), ("toyota", True, True)):
      params.put("CarParams", car.CarParams.new_message(carName=brand, openpilotLongitudinalControl=openpilot_long).to_bytes())

      assert frogpilot_variables.compute_toggles(params)["reverse_cruise_increase"] == reverse_cruise_increase, (brand, openpilot_long)


class TestSubaruSNG:
  def test_cars(self):
    params = Params()

    for brand, flags, saved, subaru_sng in (
      ("honda", SubaruFlags.SNG.value, True, False),
      ("subaru", 0, True, False),
      ("subaru", SubaruFlags.SNG.value, False, False),
      ("subaru", SubaruFlags.SNG.value, True, True),
    ):
      params.put("CarParams", car.CarParams.new_message(carName=brand, flags=flags).to_bytes())
      params.put_bool("SubaruSNG", saved)

      assert frogpilot_variables.compute_toggles(params)["subaru_sng"] == subaru_sng, (brand, flags, saved)
