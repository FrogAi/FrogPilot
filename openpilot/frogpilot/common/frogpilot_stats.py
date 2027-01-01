import time

import openpilot.cereal.messaging as messaging

from opendbc.car.structs import car
from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.common.gps import get_gps_location_service
from openpilot.common.time_helpers import system_time_valid
from openpilot.selfdrive.car.cruise import V_CRUISE_MAX, V_CRUISE_UNSET
from openpilot.system.ui.lib.multilang import tr, tr_noop, trn

State = log.SelfdriveState.OpenpilotState

DRIVE_MIN_TIME = 60  # s
SAVE_INTERVAL = 60   # s

EARTH_CIRCUMFERENCE = 40_075_000  # m, around the equator

FULL_STOP_MIN_DISTANCE = 5  # m
STEERING_MIN_CHANGE = 1     # degrees

COLLISION_ALERTS = ["fcw", "stockAeb"]

DRIVE_SERVICES = ["carControl", "carState", "selfdriveState"]

MANUAL_STATES = [State.disabled, State.overriding]

STATS: dict[str, dict] = {
  "AverageSpeed": {
    "description": tr_noop("Time spent stopped is included, such as at red lights, so this comes out lower than the speed you usually drive."),
    "kind": "average_speed",
    "title": tr_noop("Average Speed"),
  },
  "CruiseSpeedTimes": {
    "amount": lambda drive: drive.step_tracked_time * (0 < drive.sm["carState"].vCruiseCluster < V_CRUISE_UNSET and drive.sm["selfdriveState"].enabled),
    "kind": "set_speed",
    "name": lambda drive: str(round(min(drive.sm["carState"].vCruiseCluster, V_CRUISE_MAX) * CV.KPH_TO_MS, 2)),
    "title": tr_noop("Favorite Set Speed"),
  },
  "CurrentMonthsMeters": {
    "amount": lambda drive: drive.step_distance,
    "kind": "distance",
    "title": tr_noop("Distance Driven This Month"),
  },
  "Disengages": {
    "amount": lambda drive: drive.active_prev and drive.state == State.disabled,
    "kind": "count",
    "title": tr_noop("Disengagements"),
  },
  "Engages": {
    "amount": lambda drive: drive.active and not drive.active_prev,
    "kind": "count",
    "title": tr_noop("Engagements"),
  },
  "FrogPilotDrives": {
    "amount": lambda drive: drive.counted and not drive.counted_prev,
    "kind": "count",
    "title": tr_noop("Drives"),
  },
  "FrogPilotMeters": {
    "amount": lambda drive: drive.step_distance,
    "kind": "distance",
    "title": tr_noop("Distance Driven"),
  },
  "FrogPilotSeconds": {
    "amount": lambda drive: drive.step_time,
    "kind": "time",
    "title": tr_noop("Time Driven"),
  },
  "FullStops": {
    "amount": lambda drive: drive.full_stop,
    "description": tr_noop(
      "How many times your car came to a complete stop. " +
      "Creeping forward less than about 16 feet (5 m) and stopping again does not add another."
    ),
    "kind": "count",
    "title": tr_noop("Full Stops"),
    "tracked_time": "RoadTrackedTime",
  },
  "LateralTime": {
    "amount": lambda drive: drive.step_tracked_time * drive.sm["carControl"].latActive,
    "kind": "time_share",
    "title": tr_noop("Time openpilot Was Steering"),
  },
  "LeadTime": {
    "amount": lambda drive: drive.step_tracked_time * (drive.sm["carControl"].hudControl.leadVisible and not drive.sm["carState"].standstill),
    "description": tr_noop(
      "Time your car was moving while openpilot saw a vehicle ahead, near or far. " +
      "openpilot does not have to be driving, and time spent stopped does not count."
    ),
    "kind": "time_share",
    "title": tr_noop("Time With a Car Ahead"),
    "tracked_time": "RoadTrackedTime",
  },
  "LongestDistanceWithoutOverride": {
    "kind": "distance",
    "largest": lambda drive: drive.distance_without_override,
    "title": tr_noop("Longest Distance Without an Override"),
  },
  "LongitudinalTime": {
    "amount": lambda drive: drive.step_tracked_time * drive.sm["carControl"].longActive,
    "kind": "time_share",
    "title": tr_noop("Time openpilot Controlled the Speed"),
  },
  "MaxAcceleration": {
    "kind": "acceleration",
    "largest": lambda drive: drive.sm["carControl"].actuators.accel * drive.sm["carControl"].longActive,
    "title": tr_noop("Highest openpilot Acceleration"),
  },
  "Overrides": {
    "amount": lambda drive: drive.state == State.overriding and drive.state_prev != State.overriding,
    "kind": "count",
    "title": tr_noop("Overrides"),
  },
  "OverrideTime": {
    "amount": lambda drive: drive.step_tracked_time * (drive.state in MANUAL_STATES),
    "kind": "time_share",
    "title": tr_noop("Time Driving Manually"),
  },
  "PersonalityTimes": {
    "amount": lambda drive: drive.step_tracked_time * drive.sm["carControl"].longActive,
    "kind": "time_share",
    "name": lambda drive: str(drive.sm["selfdriveState"].personality).capitalize(),
    "rows": {
      tr_noop('Time With "Aggressive" Personality'): ["Aggressive"],
      tr_noop('Time With "Relaxed" Personality'): ["Relaxed"],
      tr_noop('Time With "Standard" Personality'): ["Standard"],
    },
  },
  "ReverseMeters": {
    "amount": lambda drive: drive.step_movement * (drive.sm["carState"].gearShifter == car.CarState.GearShifter.reverse),
    "description": tr_noop(
      "How far your car has gone backward in all. " +
      "It can come out low, because counting starts a little after you start the car."
    ),
    "kind": "distance",
    "short_units": True,
    "title": tr_noop("Distance Driven in Reverse"),
    "tracked_time": "RoadTrackedTime",
  },
  "RoadTrackedTime": {
    "amount": lambda drive: drive.step_tracked_time,
  },
  "StandstillTime": {
    "amount": lambda drive: drive.step_tracked_time * drive.sm["carState"].standstill,
    "kind": "time_share",
    "title": tr_noop("Time Stopped"),
  },
  "SteeringWheelTurns": {
    "amount": lambda drive: drive.step_steering / 360,
    "description": tr_noop("All the turning of your steering wheel, left and right, added up into full circles. Turning by openpilot counts too."),
    "kind": "count",
    "title": tr_noop("Full Turns of the Steering Wheel"),
    "tracked_time": "RoadTrackedTime",
  },
  "TotalEvents": {
    "amount": lambda drive: drive.alert != drive.alert_prev and drive.alert in COLLISION_ALERTS,
    "kind": "count",
    "name": lambda drive: drive.alert,
    "rows": {
      tr_noop("Collision Alerts"): COLLISION_ALERTS,
    },
  },
  "TrackedTime": {
    "amount": lambda drive: drive.step_tracked_time,
  },
  "TurnSignalTime": {
    "amount": lambda drive: drive.step_tracked_time * (drive.sm["carState"].leftBlinker != drive.sm["carState"].rightBlinker),
    "description": tr_noop("Hazard lights do not count."),
    "kind": "time_share",
    "title": tr_noop("Time With a Turn Signal On"),
    "tracked_time": "RoadTrackedTime",
  },
}

STATS_GROUPS = {
  tr_noop("Distance and Time"): ["FrogPilotMeters", "CurrentMonthsMeters", "ReverseMeters", "FrogPilotDrives", "FrogPilotSeconds", "AverageSpeed"],
  tr_noop("On the Road"): ["FullStops", "StandstillTime", "LeadTime", "TurnSignalTime", "SteeringWheelTurns", "TotalEvents"],
  tr_noop("With openpilot"): ["LateralTime", "LongitudinalTime", "CruiseSpeedTimes", "PersonalityTimes", "Engages", "Disengages", "Overrides",
                              "LongestDistanceWithoutOverride", "OverrideTime", "MaxAcceleration"],
}


class FrogPilotDrive:
  def __init__(self, params):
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

    self.gps_service = get_gps_location_service(params)

    self.stats = params.get("FrogPilotStats", return_default=True)

    self.params = params

    # Each drive has its own, which starts empty, so the last drive's messages never count
    self.sm = messaging.SubMaster([*DRIVE_SERVICES, self.gps_service])

  def save(self, block=False):
    self.params.put("FrogPilotStats", self.stats, block=block)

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

    if self.sm[self.gps_service].hasFix:
      self.position = (self.sm[self.gps_service].latitude, self.sm[self.gps_service].longitude)

    self.active = self.sm["selfdriveState"].active
    self.alert = self.sm["selfdriveState"].alertType.split("/")[0]
    self.engaged |= self.sm["selfdriveState"].enabled
    self.state = self.sm["selfdriveState"].state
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
    update_month(self.stats)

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


def get_average_speed_text(is_metric, stats):
  if not stats.get("FrogPilotSeconds"):
    return "--"

  conversion, unit = get_speed_unit(is_metric)

  speed = round(stats.get("FrogPilotMeters", 0) / stats["FrogPilotSeconds"] * conversion)

  return f"{speed} {unit}"


def get_description(key, stats):
  if key == "FrogPilotMeters":
    return get_earth_text(stats.get(key, 0))

  tracked_time = get_tracked_time(key, stats)

  description = tr(STATS[key].get("description", ""))
  if tracked_time < stats.get("TrackedTime", 0):
    description += " " + tr("This stat was added later, so it only covers your last {} of driving.").format(get_time_text(tracked_time))

  return description


def get_earth_text(meters):
  if meters < EARTH_CIRCUMFERENCE:
    return tr("That is {} of the way around the Earth.").format(get_percentage_text(meters, EARTH_CIRCUMFERENCE))
  else:
    return tr("That is {} times around the Earth.").format(f"{meters / EARTH_CIRCUMFERENCE:.1f}".replace(".", tr(".")))


def get_number(is_metric, key, number):
  kind = STATS[key]["kind"]

  if kind == "distance" and is_metric:
    number /= 1000
  elif kind == "distance":
    number *= CV.METER_TO_MILE
  elif kind == "time":
    number /= 60 * 60

  return round(number)


def get_number_text(number):
  return f"{number:,}".replace(",", tr(","))


def get_percentage_text(part, whole):
  if whole == 0:
    percentage = 0
  else:
    percentage = round(100 * part / whole)

  return tr("{}%").format(percentage)


def get_rows(keys):
  rows = []
  for key in keys:
    if "title" in STATS[key]:
      rows.append((STATS[key]["title"], key, None))

    for title, names in STATS[key].get("rows", {}).items():
      rows.append((title, key, names))

  return rows


def get_set_speed_text(is_metric, times):
  if not times:
    return "--"

  conversion, unit = get_speed_unit(is_metric)

  shown_times = {}
  for name, seconds in times.items():
    speed = round(float(name) * conversion)
    shown_times[speed] = shown_times.get(speed, 0) + seconds

  speed, seconds = max(shown_times.items(), key=lambda item: item[1])

  return tr("{} ({})").format(f"{speed} {unit}", get_time_text(seconds))


def get_speed_unit(is_metric):
  if is_metric:
    return CV.MS_TO_KPH, tr("km/h")
  else:
    return CV.MS_TO_MPH, tr("mph")


def get_text(is_metric, key, names, stats):
  kind = STATS[key]["kind"]

  update_month(stats)

  if kind == "average_speed":
    return get_average_speed_text(is_metric, stats)
  elif kind == "set_speed":
    return get_set_speed_text(is_metric, stats.get(key, {}))

  if names:
    value = sum([stats.get(key, {}).get(name, 0) for name in names])
  else:
    value = stats.get(key, 0)

  if kind == "acceleration":
    return tr("{} m/s²").format(f"{value:.2f}".replace(".", tr(".")))
  elif STATS[key].get("short_units") and value < 1000 and is_metric:
    meters = round(value)

    return trn("{} meter", "{} meters", meters).format(get_number_text(meters))
  elif STATS[key].get("short_units") and value * CV.METER_TO_MILE < 1 and not is_metric:
    feet = round(value * CV.METER_TO_FOOT)

    return trn("{} foot", "{} feet", feet).format(get_number_text(feet))
  elif kind == "time":
    return get_time_text(value)
  elif kind == "time_share":
    return tr("{} ({})").format(get_time_text(value), get_percentage_text(value, get_tracked_time(key, stats)))

  number = get_number(is_metric, key, value)

  text = get_number_text(number)

  if kind == "distance" and is_metric:
    return tr("{} km").format(text)
  elif kind == "distance":
    return trn("{} mile", "{} miles", number).format(text)
  else:
    return text


def get_time_text(seconds):
  minutes = round(seconds / 60)

  if minutes < 60:
    return trn("{} minute", "{} minutes", minutes).format(minutes)

  hours = round(seconds / (60 * 60))

  return trn("{} hour", "{} hours", hours).format(get_number_text(hours))


def get_tracked_time(key, stats):
  return stats.get(STATS[key].get("tracked_time", "TrackedTime"), 0)


def reset(params):
  stats = params.get("FrogPilotStats", return_default=True)

  params.put("FrogPilotStats", {key: value for key, value in stats.items() if key == "StatsMoveId"}, block=True)


def update_month(stats):
  month = time.gmtime().tm_mon

  if month != stats.get("Month") and system_time_valid():
    stats["CurrentMonthsMeters"] = 0
    stats["Month"] = month
