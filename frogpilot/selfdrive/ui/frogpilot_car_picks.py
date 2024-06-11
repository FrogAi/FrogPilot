#!/usr/bin/env python3
import json

from openpilot.selfdrive.car.body.values import CAR as BODY
from openpilot.selfdrive.car.nissan.values import CAR as NISSAN
from openpilot.selfdrive.car.values import PLATFORMS

from openpilot.frogpilot.common import frogpilot_paths


def get_car_picks():
  # comma gives this Leaf no name. Picked as the other Leaf, its seat belt reads as unbuckled even while buckled
  cars: list[tuple[str, str]] = [("Nissan Leaf 2018-23 (seat belt alert while buckled)", NISSAN.NISSAN_LEAF_IC)]
  for platform in PLATFORMS.values():
    if platform != BODY.COMMA_BODY:
      for name in platform.config.names_before_init + [car_docs.name for car_docs in platform.config.car_docs]:
        cars.append((name.replace("Š", "S"), platform))  # "Š" sorts after every other letter

  # The first platform with a name keeps it
  picks: dict[str, dict[str, dict]] = {}
  for name, platform in sorted(cars, key=lambda car: car[0].lower()):
    picks.setdefault(name.split()[0], {}).setdefault(name, {"name": name, "platform": platform})

  return [{"name": make, "options": list(options.values())} for make, options in picks.items()]


if __name__ == "__main__":
  with open(frogpilot_paths.CAR_PICKS_PATH, "w") as f:
    json.dump(get_car_picks(), f)
