import json
import time

from cereal import car, log
from openpilot.common.conversions import Conversions as CV
from openpilot.common.time import system_time_valid
from openpilot.selfdrive.controls.lib.drive_helpers import V_CRUISE_MAX, V_CRUISE_UNSET

State = log.ControlsState.OpenpilotState

DRIVE_MIN_TIME = 60  # s
SAVE_INTERVAL = 60   # s

FULL_STOP_MIN_DISTANCE = 5  # m
STEERING_MIN_CHANGE = 1     # degrees

COLLISION_ALERTS = ["fcw", "stockAeb"]

DRIVE_SERVICES = ["carControl", "carState", "controlsState"]
GPS_SERVICES = ["gpsLocation", "gpsLocationExternal"]

MANUAL_STATES = [State.disabled, State.overriding]

SHOWN_FIELDS = ["description", "kind", "short_units", "tracked_time"]

STATS: dict[str, dict] = {
  "AverageSpeed": {
    "description": "Time spent stopped is included, such as at red lights, so this comes out lower than the speed you usually drive.",
    "kind": "average_speed",
    "title": "Average Speed",
  },
  "CruiseSpeedTimes": {
    "amount": lambda drive: drive.step_tracked_time * (drive.sm["controlsState"].enabled and 0 < drive.sm["controlsState"].vCruiseCluster < V_CRUISE_UNSET),
    "kind": "set_speed",
    "name": lambda drive: str(round(min(drive.sm["controlsState"].vCruiseCluster, V_CRUISE_MAX) * CV.KPH_TO_MS, 2)),
    "title": "Favorite Set Speed",
  },
  "CurrentMonthsMeters": {
    "amount": lambda drive: drive.step_distance,
    "kind": "distance",
    "title": "Distance Driven This Month",
  },
  "Disengages": {
    "amount": lambda drive: drive.active_prev and drive.state == State.disabled,
    "kind": "count",
    "title": "Disengagements",
  },
  "Engages": {
    "amount": lambda drive: drive.active and not drive.active_prev,
    "kind": "count",
    "title": "Engagements",
  },
  "ExperimentalModeTime": {
    "amount": lambda drive: drive.step_tracked_time * (drive.sm["carControl"].longActive and drive.sm["controlsState"].experimentalMode),
    "kind": "time_share",
    "title": 'Time in "Experimental Mode"',
  },
  "FrogPilotDrives": {
    "amount": lambda drive: drive.counted and not drive.counted_prev,
    "kind": "count",
    "title": "Drives",
  },
  "FrogPilotMeters": {
    "amount": lambda drive: drive.step_distance,
    "kind": "distance",
    "title": "Distance Driven",
  },
  "FrogPilotSeconds": {
    "amount": lambda drive: drive.step_time,
    "kind": "time",
    "title": "Time Driven",
  },
  "FullStops": {
    "amount": lambda drive: drive.full_stop,
    "description": (
      "How many times your car came to a complete stop. " +
      "Creeping forward less than about 16 feet (5 m) and stopping again does not add another."
    ),
    "kind": "count",
    "title": "Full Stops",
    "tracked_time": "RoadTrackedTime",
  },
  "LateralTime": {
    "amount": lambda drive: drive.step_tracked_time * drive.sm["carControl"].latActive,
    "kind": "time_share",
    "title": "Time openpilot Was Steering",
  },
  "LeadTime": {
    "amount": lambda drive: drive.step_tracked_time * (drive.sm["carControl"].hudControl.leadVisible and not drive.sm["carState"].standstill),
    "description": (
      "Time your car was moving while openpilot saw a vehicle ahead, near or far. " +
      "openpilot does not have to be driving, and time spent stopped does not count."
    ),
    "kind": "time_share",
    "title": "Time With a Car Ahead",
    "tracked_time": "RoadTrackedTime",
  },
  "LongestDistanceWithoutOverride": {
    "kind": "distance",
    "largest": lambda drive: drive.distance_without_override,
    "title": "Longest Distance Without an Override",
  },
  "LongitudinalTime": {
    "amount": lambda drive: drive.step_tracked_time * drive.sm["carControl"].longActive,
    "kind": "time_share",
    "title": "Time openpilot Controlled the Speed",
  },
  "MaxAcceleration": {
    "kind": "acceleration",
    "largest": lambda drive: drive.sm["carControl"].actuators.accel * drive.sm["carControl"].longActive,
    "title": "Highest openpilot Acceleration",
  },
  "Overrides": {
    "amount": lambda drive: drive.state == State.overriding and drive.state_prev != State.overriding,
    "kind": "count",
    "title": "Overrides",
  },
  "OverrideTime": {
    "amount": lambda drive: drive.step_tracked_time * (drive.state in MANUAL_STATES),
    "kind": "time_share",
    "title": "Time Driving Manually",
  },
  "PersonalityTimes": {
    "amount": lambda drive: drive.step_tracked_time * drive.sm["carControl"].longActive,
    "kind": "time_share",
    "name": lambda drive: str(drive.sm["controlsState"].personality).capitalize(),
    "rows": {
      'Time With "Aggressive" Personality': ["Aggressive"],
      'Time With "Relaxed" Personality': ["Relaxed"],
      'Time With "Standard" Personality': ["Standard"],
    },
  },
  "ReverseMeters": {
    "amount": lambda drive: drive.step_movement * (drive.sm["carState"].gearShifter == car.CarState.GearShifter.reverse),
    "description": (
      "How far your car has gone backward in all. " +
      "It can come out low, because counting starts a little after you start the car."
    ),
    "kind": "distance",
    "short_units": True,
    "title": "Distance Driven in Reverse",
    "tracked_time": "RoadTrackedTime",
  },
  "RoadTrackedTime": {
    "amount": lambda drive: drive.step_tracked_time,
  },
  "StandstillTime": {
    "amount": lambda drive: drive.step_tracked_time * drive.sm["carState"].standstill,
    "kind": "time_share",
    "title": "Time Stopped",
  },
  "SteeringWheelTurns": {
    "amount": lambda drive: drive.step_steering / 360,
    "description": "All the turning of your steering wheel, left and right, added up into full circles. Turning by openpilot counts too.",
    "kind": "count",
    "title": "Full Turns of the Steering Wheel",
    "tracked_time": "RoadTrackedTime",
  },
  "TotalEvents": {
    "amount": lambda drive: drive.alert != drive.alert_prev and drive.alert in COLLISION_ALERTS,
    "kind": "count",
    "name": lambda drive: drive.alert,
    "rows": {
      "Collision Alerts": COLLISION_ALERTS,
    },
  },
  "TrackedTime": {
    "amount": lambda drive: drive.step_tracked_time,
  },
  "TurnSignalTime": {
    "amount": lambda drive: drive.step_tracked_time * (drive.sm["carState"].leftBlinker != drive.sm["carState"].rightBlinker),
    "description": "Hazard lights do not count.",
    "kind": "time_share",
    "title": "Time With a Turn Signal On",
    "tracked_time": "RoadTrackedTime",
  },
}

STATS_GROUPS = {
  "Distance and Time": ["FrogPilotMeters", "CurrentMonthsMeters", "ReverseMeters", "FrogPilotDrives", "FrogPilotSeconds", "AverageSpeed"],
  "On the Road": ["FullStops", "StandstillTime", "LeadTime", "TurnSignalTime", "SteeringWheelTurns", "TotalEvents"],
  "With openpilot": ["LateralTime", "LongitudinalTime", "ExperimentalModeTime", "CruiseSpeedTimes", "PersonalityTimes", "Engages", "Disengages",
                     "Overrides", "LongestDistanceWithoutOverride", "OverrideTime", "MaxAcceleration"],
}


class FrogPilotDrive:
  def __init__(self, params, sm):
    self.active = False
    self.active_prev = False
    self.counted = False
    self.counted_prev = False
    self.engaged = False
    self.full_stop = False

    self.distance_since_stop = 0.0
    self.distance_without_override = 0.0
    self.steering_angle = 0.0
    self.step_distance = 0.0
    self.step_movement = 0.0
    self.step_steering = 0.0
    self.step_time = 0.0
    self.step_tracked_time = 0.0

    self.alert = ""
    self.alert_prev = ""

    self.position = None

    self.start_time = time.monotonic()
    self.save_time = self.start_time
    self.update_time = self.start_time

    self.state = State.disabled
    self.state_prev = State.disabled

    self.stats = get_stats(params)

    self.params = params

    self.sm = sm

  def save(self, block=False):
    if block:
      self.params.put("FrogPilotStats", json.dumps(self.stats))
    else:
      self.params.put_nonblocking("FrogPilotStats", json.dumps(self.stats))

  def update(self):
    self.active_prev = self.active
    self.alert_prev = self.alert
    self.counted_prev = self.counted
    self.state_prev = self.state

    first_reading = not self.sm.seen["carState"]
    self.sm.update(0)

    now = time.monotonic()
    self.step_time = now - self.update_time
    self.update_time = now

    if all(self.sm.seen[service] for service in DRIVE_SERVICES):
      self.step_tracked_time = self.step_time

    for service in GPS_SERVICES:
      if self.sm[service].hasFix:
        self.position = (self.sm[service].latitude, self.sm[service].longitude)

    self.active = self.sm["controlsState"].active
    self.alert = self.sm["controlsState"].alertType.split("/")[0]
    self.engaged |= self.sm["controlsState"].enabled
    self.state = self.sm["controlsState"].state
    self.step_distance = max(0, self.sm["carState"].vEgo) * self.step_time
    self.step_movement = abs(self.sm["carState"].vEgo) * self.step_time

    self.counted = now - self.start_time >= DRIVE_MIN_TIME and self.engaged

    if first_reading:
      self.steering_angle = self.sm["carState"].steeringAngleDeg

    steering_change = abs(self.sm["carState"].steeringAngleDeg - self.steering_angle)

    if steering_change >= STEERING_MIN_CHANGE:
      self.steering_angle = self.sm["carState"].steeringAngleDeg
      self.step_steering = steering_change
    else:
      self.step_steering = 0.0

    self.full_stop = self.distance_since_stop >= FULL_STOP_MIN_DISTANCE and self.sm["carState"].standstill

    if self.sm["carState"].standstill:
      self.distance_since_stop = 0.0
    else:
      self.distance_since_stop += self.step_movement

    if self.state in MANUAL_STATES:
      self.distance_without_override = 0.0
    else:
      self.distance_without_override += self.step_distance

    self.update_stats()

    if now - self.save_time >= SAVE_INTERVAL:
      self.save()
      self.save_time = now

  def update_stats(self):
    month = time.gmtime().tm_mon

    if month != self.stats.get("Month") and system_time_valid():
      self.stats["CurrentMonthsMeters"] = 0
      self.stats["Month"] = month

    for key, stat in STATS.items():
      if "largest" in stat:
        self.stats[key] = max(self.stats.get(key, 0), stat["largest"](self))
      elif "name" in stat:
        amount = stat["amount"](self)

        if amount:
          name = stat["name"](self)

          amounts = self.stats.setdefault(key, {})
          amounts[name] = amounts.get(name, 0) + amount
      elif "amount" in stat:
        self.stats[key] = self.stats.get(key, 0) + stat["amount"](self)


def get_rows():
  rows = []
  for heading, keys in STATS_GROUPS.items():
    rows.append({"heading": heading})

    for key in keys:
      shown = {"key": key} | {field: STATS[key][field] for field in SHOWN_FIELDS if field in STATS[key]}

      if "title" in STATS[key]:
        rows.append(shown | {"names": [], "title": STATS[key]["title"]})

      for title, names in STATS[key].get("rows", {}).items():
        rows.append(shown | {"names": names, "title": title})

  return rows


def get_stats(params):
  try:
    return json.loads(params.get("FrogPilotStats") or "{}")
  except ValueError:
    return {}
