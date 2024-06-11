import json
import math
import requests
import threading

from itertools import pairwise

from cereal import log
from openpilot.common.swaglog import cloudlog

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_settings_copy, frogpilot_stats, frogpilot_variables

MAX_CALLS = 3


class FrogPilotCheckIn:
  def __init__(self, api, params, params_copy):
    self.due = False

    self.sent_stats = None

    self.position = None

    self.frogpilot_api = api

    # Held by a drive until its last save, and by a move while it replaces the counts
    self.stats_lock = threading.Lock()
    self.thread = threading.Thread()

    self.params = params
    self.params_copy = params_copy

  def check_in(self):
    if self.position is not None and self.params.get_bool("ShareFrogPilotData"):
      self.params.put("NearestCity", json.dumps(get_nearest_city(*self.position)))

    stats_wanted = False

    for _ in range(MAX_CALLS):
      body = json.dumps(self.get_body(stats_wanted), separators=(",", ":")).encode()

      try:
        response = self.frogpilot_api.request("POST", "check-in", body)
      except (requests.RequestException, RuntimeError):
        return

      if response.status_code != 200:
        return

      answer = response.json()

      if "move" not in answer:
        return

      stats_wanted = "stats" not in answer["move"]

      if not stats_wanted and not self.replace_stats(answer["move"]):
        return

  def get_body(self, stats_wanted):
    stats = frogpilot_stats.get_stats(self.params)
    driving = json.loads(json.dumps(stats), parse_float=lambda number: round(float(number), 2))

    stats_move_id = driving.pop("StatsMoveId", None)

    body = {}

    sharing = frogpilot_variables.get_param(self.params, "ShareFrogPilotData")

    if sharing:
      body["stats"] = self.get_shared_stats(driving)
    elif sharing is False:
      body["stats"] = None

    if stats_wanted:
      body["move"] = {"stats": driving}

      self.sent_stats = stats
    elif stats_move_id is not None:
      body["move"] = {"done": stats_move_id}

    return body

  def get_shared_stats(self, driving):
    toggles = frogpilot_variables.compute_toggles(self.params)
    for key in ["applies", "holds_one_speed", "stats"]:
      del toggles[key]

    shared_stats = {"driving": driving, "toggles": toggles, **json.loads(self.params.get("NearestCity") or "{}")}

    CP = frogpilot_variables.FrogPilotSettings(self.params).CP

    if CP is not None:
      shared_stats["brand"] = CP.carName
      shared_stats["car"] = CP.carFingerprint

    return shared_stats

  def replace_stats(self, move):
    with self.stats_lock:
      unchanged = frogpilot_stats.get_stats(self.params) == self.sent_stats

      if unchanged:
        self.params.put("FrogPilotStats", json.dumps(move["stats"] | {"StatsMoveId": move["id"]}))
        frogpilot_settings_copy.copy_key("FrogPilotStats", self.params, self.params_copy)

    return unchanged

  def run(self):
    # A connection left open can end unnoticed while the device is offline, and this check-in would be lost on it
    self.frogpilot_api.session.close()

    try:
      self.check_in()
    except Exception:
      cloudlog.exception("Failed to check in with FrogPilot")

  def step(self, device_state):
    if self.due and device_state.networkType != log.DeviceState.NetworkType.none and not device_state.started and not self.thread.is_alive():
      self.due = False

      self.thread = threading.Thread(daemon=True, target=self.run)
      self.thread.start()


def get_corners(points):
  return zip(points[::2], points[1::2], strict=True)


def get_nearest_city(latitude, longitude):
  country, state = get_region(latitude, longitude)

  with open(frogpilot_paths.CITIES_PATH, "rb") as f:
    cities = json.load(f)

  distances = []
  for city, *states, city_latitude, city_longitude in cities.get(country, []):
    if states in ([], [state]):
      distances.append((haversine(latitude, longitude, city_latitude, city_longitude), city))

  names = {"country": country}

  if distances:
    names["city"] = min(distances)[1]

  if state != "N/A":
    names["state"] = state

  return names


def get_region(latitude, longitude):
  with open(frogpilot_paths.BORDERS_PATH, "rb") as f:
    borders = json.load(f)

  inside = set()
  for regions, *points in borders["outlines"]:
    for (start_latitude, start_longitude), (end_latitude, end_longitude) in pairwise(get_corners(points)):
      if (start_latitude > latitude) != (end_latitude > latitude):
        part = (latitude - start_latitude) / (end_latitude - start_latitude)

        if start_longitude + part * (end_longitude - start_longitude) > longitude:
          inside ^= set(regions)

  # The borders are simplified, so a place at the coast can be just outside them
  if not inside:
    coast = []
    for regions, *points in borders["outlines"]:
      if len(regions) == 1:
        coast.extend([(haversine(latitude, longitude, *corner), regions) for corner in get_corners(points)])

    inside = min(coast)[1]

  return borders["regions"][min(inside)]


def haversine(latitude, longitude, place_latitude, place_longitude):
  height = math.sin(math.radians(place_latitude - latitude) / 2) ** 2
  width = math.sin(math.radians(place_longitude - longitude) / 2) ** 2

  return height + math.cos(math.radians(latitude)) * math.cos(math.radians(place_latitude)) * width
