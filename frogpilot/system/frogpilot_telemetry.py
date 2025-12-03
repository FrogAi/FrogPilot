#!/usr/bin/env python3
import capnp
import ctypes
import gc
import hashlib
import hmac
import json
import os
import requests
import time
import zstandard

from pathlib import Path

import cereal.messaging as messaging

from cereal import log
from openpilot.common.api import get_key_pair
from openpilot.common.params import Params
from openpilot.common.utils import LOG_COMPRESSION_LEVEL
from openpilot.system import sentry
from openpilot.system.loggerd.uploader import listdir_by_creation
from openpilot.system.loggerd.xattr_cache import getxattr, setxattr

from openpilot.frogpilot.common import frogpilot_api, frogpilot_paths, frogpilot_utilities, frogpilot_variables

MAX_LOG_SIZE = 256 * 1024 * 1024

EXCLUDED_CAN_ADDRESSES = {
  "chrysler": frozenset((0x3E0, 0x4D3)),
  "ford": frozenset((0x5, 0x6, 0x84, 0x21E, 0x306, 0x3F3, 0x3F4, 0x40A, 0x454, 0x462, 0x463, 0x464, 0x465, 0x466, 0x467, 0x473, 0x47E)),
  "gm": frozenset((0x137, 0x260, 0x261, 0x262, 0x264, 0x32A, 0x4E1, 0x514, 0x741, 0x743)),
  "honda": frozenset((0x40C, 0x651)),
  "hyundai": frozenset((0x2D2, 0x301, 0x332, 0x333, 0x374)),
  "mazda": frozenset((0x40A, 0x439)),
  "psa": frozenset((0x492, 0x4B2)),
  "rivian": frozenset((0x342, 0x349)),
  "subaru": frozenset((0x6A1, 0x6BC)),
  "tesla": frozenset((0x4F, 0x309, 0x324, 0x3B9, 0x3D8, 0x405, 0x528, 0x718)),
  "toyota": frozenset((0x3D2, 0x413, 0x580, 0x581, 0x582, 0x675, 0x676)),
  "volkswagen": frozenset((0x36F, 0x374, 0x378, 0x37B, 0x486, 0x5D2, 0x6B2, 0x6B4, 0x7D0, 0x1A5555B8, 0x1A555628)),
}

EXCLUDED_MESSAGE_TYPES = frozenset((
  "accelerometer2",
  "androidLog",
  "audioFeedback",
  "bookmarkButton",
  "boot",
  "cameraOdometry",
  "clocks",
  "customReservedRawData0",
  "customReservedRawData1",
  "customReservedRawData2",
  "deviceState",
  "driverCameraState",
  "driverEncodeData",
  "driverEncodeIdx",
  "driverStateV2",
  "drivingModelData",
  "errorLogMessage",
  "frogpilotDeviceState",
  "frogpilotProcessState",
  "frogpilotSignReading",
  "frogpilotUIEvent",
  "frogpilotUIRequest",
  "gnssMeasurements",
  "gpsLocation",
  "gpsLocationExternal",
  "gpsNMEA",
  "gyroscope2",
  "lightSensor",
  "liveLocationKalman",
  "livePose",
  "liveTracks",
  "livestreamDriverEncodeData",
  "livestreamDriverEncodeIdx",
  "livestreamRoadEncodeData",
  "livestreamRoadEncodeIdx",
  "livestreamWideRoadEncodeData",
  "livestreamWideRoadEncodeIdx",
  "logMessage",
  "magnetometer",
  "managerState",
  "mapRenderState",
  "mapdExtendedOut",
  "mapdIn",
  "microphone",
  "model",
  "navInstruction",
  "navModel",
  "navRoute",
  "navThumbnail",
  "peripheralState",
  "procLog",
  "qRoadEncodeData",
  "qRoadEncodeIdx",
  "qcomGnss",
  "rawAudioData",
  "roadCameraState",
  "roadEncodeData",
  "roadEncodeIdx",
  "soundPressure",
  "temperatureSensor",
  "temperatureSensor2",
  "testJoystick",
  "thePondRequest",
  "thumbnail",
  "touch",
  "ubloxGnss",
  "ubloxRaw",
  "uiDebug",
  "uiPlan",
  "uploaderState",
  "userBookmark",
  "userFlag",
  "wideRoadCameraState",
  "wideRoadEncodeData",
  "wideRoadEncodeIdx",
))

REMOVED_FIELDS = {
  "carParams": ("carVin",),
}

REPLACEMENT_FIELDS = {
  "carControl": {"orientationNED.2": 0},
  "controlsState": {"alertText1": "", "alertText2": ""},
  "frogpilotControlsState": {"alertText1": "", "alertText2": ""},
  "frogpilotPlan": {"frogpilotToggles": "", "gpsBearing": 0, "themeUpdateCount": 0, "weatherDaytime": False, "wheelImageUpdateCount": 0},
  "frogpilotSelfdriveState": {"alertText1": "", "alertText2": ""},
  "longitudinalPlan": {"processingDelay": 0},
  "mapdOut": {"roadName": "", "wayId": 0, "wayName": "", "wayRef": ""},
  "modelV2": {"leads": [], "rawPredictions": b""},
  "selfdriveState": {"alertText1": "", "alertText2": ""},
}

WHITELIST_FIELDS = {
  "driverMonitoringState": (),
  "initData": ("gitCommit", "version"),
}

WHITELIST_PARAMS = ("DrivingModel", "ModelRandomizer", "RandomizedModel")


def get_car_make(data, schema):
  try:
    for event in schema.Event.read_multiple_bytes(data):
      try:
        if event.which() == "carParams":
          car_params = event.carParams

          if hasattr(car_params, "brand"):
            return car_params.brand

          return car_params.carName
      except capnp.KjException:
        continue
  except capnp.KjException:
    pass

  return frogpilot_variables.get_frogpilot_toggles().car_make


def filter_log(data, schema):
  car_fingerprint = None

  fingerprinting = False

  excluded_can_addresses = EXCLUDED_CAN_ADDRESSES.get(get_car_make(data, schema))

  filtered_data = bytearray()

  try:
    for event in schema.Event.read_multiple_bytes(data):
      try:
        which = event.which()
      except capnp.KjException:
        continue

      if which == "sentinel" and event.sentinel.type == "startOfRoute":
        fingerprinting = True
      elif which == "carParams":
        car_fingerprint = event.carParams.carFingerprint
        fingerprinting = False
      elif which == "carState":
        fingerprinting = False

      if which in EXCLUDED_MESSAGE_TYPES or which.endswith("DEPRECATED"):
        continue

      if which in ("can", "sendcan") and fingerprinting:
        continue

      builder = event.as_builder()

      if which == "can" and excluded_can_addresses:
        kept_frames = [frame for frame in event.can if frame.address not in excluded_can_addresses]

        if len(kept_frames) != len(event.can):
          builder.can = kept_frames

      if which in REMOVED_FIELDS:
        message = getattr(builder, which)

        for field in REMOVED_FIELDS[which]:
          message.disown(field)

      if which in REPLACEMENT_FIELDS:
        message = getattr(builder, which)

        for field, value in REPLACEMENT_FIELDS[which].items():
          target = message
          *parents, field = field.split(".")

          for parent in parents:
            target = getattr(target, parent)

          if field.isdigit():
            index = int(field)
            if index < len(target):
              target[index] = value
          elif hasattr(target, field):
            setattr(target, field, value)

      elif which in WHITELIST_FIELDS:
        kept = builder.init(which)
        source = getattr(event, which)

        for field in WHITELIST_FIELDS[which]:
          setattr(kept, field, getattr(source, field))

        if which == "initData":
          kept.params.entries = [{"key": entry.key, "value": entry.value} for entry in source.params.entries if entry.key in WHITELIST_PARAMS]

      filtered_data.extend(builder.to_bytes())
  except capnp.KjException:
    pass

  return car_fingerprint, filtered_data


class FrogPilotTelemetry:
  def __init__(self):
    self.params = Params()

    self.frogpilot_api = frogpilot_api.FrogPilotAPI(self.params)

    self.private_key = get_key_pair()[1]

    self.git_commit = self.params.get("GitCommit")
    self.schemas = {self.git_commit: log}

    self.retry_at = 0

    self.car_fingerprint = None
    self.car_fingerprint_route = None

    self.decompressor = zstandard.ZstdDecompressor()

    self.session = requests.Session()

    self.sm = messaging.SubMaster(["deviceState", "frogpilotProcessState"])

    self.share_from_next_segment()

  def finish_upload(self, path):
    if path.suffix == ".hevc" and not frogpilot_utilities.is_FrogsGoMoo():
      path.unlink()
      path.with_suffix(".json").unlink()
    else:
      try:
        setxattr(path, frogpilot_variables.UPLOAD_ATTR_NAME, frogpilot_variables.UPLOAD_DONE)
      except FileNotFoundError:
        pass

  def mark_shared_logs(self):
    if self.route is not None and self.first_segment is not None:
      for log_root in frogpilot_paths.LOG_ROOTS:
        for segment_path in log_root.glob(f"{self.route}--*"):
          if (segment_path / "rlog.lock").exists():
            continue

          if int(segment_path.name.rpartition("--")[2]) < self.first_segment:
            continue

          if getxattr(segment_path, frogpilot_variables.UPLOAD_ATTR_NAME) is None:
            setxattr(segment_path, frogpilot_variables.UPLOAD_ATTR_NAME, frogpilot_variables.UPLOAD_PENDING)

    route = self.params.get("CurrentRoute")

    if route != self.route:
      self.route = route
      self.first_segment = 0

  def pending(self, sharing):
    paths = sorted(frogpilot_paths.SPEED_LIMIT_CAPTURES_PATH.glob("*.hevc"))
    if sharing:
      paths = [Path(log_root, segment) for log_root in frogpilot_paths.LOG_ROOTS for segment in listdir_by_creation(log_root)] + paths

    for path in paths:
      if frogpilot_utilities.has_pending_telemetry(path):
        yield path

  def pending_archive(self):
    for log_root in frogpilot_paths.LOG_ROOTS:
      for segment in listdir_by_creation(log_root):
        route, _, number = segment.rpartition("--")
        if not route or not number.isdigit():
          continue

        try:
          names = os.listdir(Path(log_root, segment))
        except FileNotFoundError:
          continue

        if any(name.endswith(".lock") for name in names):
          continue

        for name in frogpilot_variables.DRIVE_ARCHIVE_FILES:
          path = Path(log_root, segment, name)
          if name not in names:
            continue

          try:
            archived = getxattr(path, frogpilot_variables.DRIVE_ARCHIVE_ATTR_NAME)
          except FileNotFoundError:
            continue

          if archived is None:
            yield route, int(number), path

  def schema(self, git_commit):
    if git_commit not in self.schemas:
      self.schemas[git_commit] = frogpilot_utilities.load_log_schema(git_commit)
    return self.schemas[git_commit]

  def share_from_next_segment(self):
    self.route = self.params.get("CurrentRoute")
    self.first_segment = None

    if self.route is not None:
      for log_root in frogpilot_paths.LOG_ROOTS:
        for lock_path in log_root.glob(f"{self.route}--*/rlog.lock"):
          self.first_segment = int(lock_path.parent.name.rpartition("--")[2]) + 1

  def upload_id(self, name):
    return hmac.new(self.private_key.encode(), name.encode(), "sha256").hexdigest()[:32]

  def upload(self, path):
    if path.suffix == ".hevc":
      data = path.read_bytes()

      descriptor = {**json.loads(path.with_suffix(".json").read_text()), "capture_id": self.upload_id(path.stem)}
      endpoint = "/v1/captures"
      upload_kind = "capture"
    else:
      raw_data = self.decompressor.decompress((path / "rlog.zst").read_bytes(), max_output_size=MAX_LOG_SIZE)
      git_commit = next(log.Event.read_multiple_bytes(raw_data)).initData.gitCommit
      schema = self.schema(git_commit)

      car_fingerprint, filtered_data = filter_log(raw_data, schema)
      data = zstandard.ZstdCompressor(level=LOG_COMPRESSION_LEVEL).compress(filtered_data)

      route, _, segment = path.name.rpartition("--")
      if car_fingerprint is not None:
        self.car_fingerprint, self.car_fingerprint_route = car_fingerprint, route
      elif route == self.car_fingerprint_route:
        car_fingerprint = self.car_fingerprint

      descriptor = {"car_fingerprint": car_fingerprint, "route_id": self.upload_id(route), "segment": int(segment)}
      endpoint = "/v1/telemetry"
      upload_kind = "telemetry"

    result = self.frogpilot_api.post_json(endpoint, {**descriptor, "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}, self.session)

    if result:
      if not self.can_upload():
        return False

      self.frogpilot_api.put_upload(result["upload"], data, path.name, upload_kind, self.session)

    return True

  def upload_archive(self, route, segment, path):
    with open(path, "rb") as file:
      sha256 = hashlib.file_digest(file, "sha256").hexdigest()

    descriptor = {"file": path.name, "route": route, "segment": segment, "sha256": sha256, "size_bytes": path.stat().st_size}
    result = self.frogpilot_api.post_json("/v1/drive-archive", descriptor, self.session)

    if result:
      if not self.can_upload():
        return False

      with open(path, "rb") as file:
        self.frogpilot_api.put_upload(result["upload"], file, path.name, "drive_archive", self.session)

    return True

  def can_upload(self):
    self.sm.update(0)

    if self.sm["deviceState"].started:
      return False

    return frogpilot_utilities.is_unmetered_network(self.sm["deviceState"])

  def update(self):
    self.sm.update(0)

    frogpilot_toggles = frogpilot_variables.get_frogpilot_toggles(self.sm)
    sharing = frogpilot_toggles.telemetry_sharing

    if sharing:
      self.mark_shared_logs()
    else:
      self.share_from_next_segment()

    if time.monotonic() < self.retry_at or not self.can_upload():
      return

    if self.private_key and (sharing or frogpilot_utilities.is_FrogsGoMoo()):
      for path in self.pending(sharing):
        if not self.can_upload():
          return

        try:
          if not self.upload(path):
            return
        except frogpilot_api.FrogPilotAPIRejection as error:
          self.retry_at = time.monotonic() + 60 * 60
          print(f"Telemetry upload refused ({error})")

          self.finish_upload(path)
          return
        except (frogpilot_api.FrogPilotAPIError, requests.exceptions.RequestException) as error:
          self.retry_at = time.monotonic() + 60 * 60
          print(f"Error uploading telemetry ({error})")
          return
        except FileNotFoundError:
          continue
        except Exception as error:
          sentry.capture_exception(error, crash_log=False)

        self.finish_upload(path)

      self.schemas = {self.git_commit: log}

    if frogpilot_utilities.is_FrogsGoMoo():
      for route, segment, path in self.pending_archive():
        if not self.can_upload():
          return

        try:
          if not self.upload_archive(route, segment, path):
            return

          setxattr(path, frogpilot_variables.DRIVE_ARCHIVE_ATTR_NAME, frogpilot_variables.UPLOAD_DONE)
        except FileNotFoundError:
          continue
        except (frogpilot_api.FrogPilotAPIError, requests.exceptions.RequestException) as error:
          self.retry_at = time.monotonic() + 60 * 60
          print(f"Error archiving drive ({error})")
          return


def main():
  frogpilot_telemetry = FrogPilotTelemetry()

  libc = ctypes.CDLL("libc.so.6")

  while True:
    try:
      frogpilot_telemetry.update()
    except Exception as error:
      sentry.capture_exception(error, crash_log=False)

    gc.collect()
    libc.malloc_trim(0)

    time.sleep(60)


if __name__ == "__main__":
  main()
