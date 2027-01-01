import json
import zstandard as zstd

from opendbc.car.hyundai.values import HyundaiFlags
from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase

from openpilot.frogpilot.system.loggerd import frogpilot_log_filter

MARKER = "MARK"
VIN = "ABCDEFGHJKLMNPRST"

CHRYSLER_ADDRESS = 0x4D3
HYUNDAI_ADDRESS = 0x371
PSA_ADDRESS = 0x552
SHARED_ADDRESS = 0x100
TESLA_ADDRESS = 0x2B9
TOYOTA_ADDRESS = 0x580

TRACEBACK = """Traceback (most recent call last):
  File "/data/first.py", line 1, in first
    second()
  File "/data/second.py", line 2, in second
    raise ValueError("words")
ValueError: words"""


def fill(struct, names):
  for name in names:
    proto = struct.schema.fields[name].proto

    if name == "deprecated":
      continue
    elif proto.which() == "group" or proto.slot.type.which() == "struct":
      child = struct.init(name)
      fill(child, child.schema.fields)
      continue

    kind = proto.slot.type.which()
    if kind == "list":
      kind = f"list of {proto.slot.type.list.elementType.which()}"

    if kind in ("data", "text"):
      setattr(struct, name, MARKER)
    elif kind in ("list of data", "list of text"):
      setattr(struct, name, [MARKER])
    elif kind == "list of struct":
      child = struct.init(name, 1)[0]
      fill(child, child.schema.fields)


def filter_events(events, last_CP=None):
  filtered_log, _ = frogpilot_log_filter.filter_log(zstd.compress(b"".join(event.to_bytes() for event in events)), last_CP)
  data = zstd.decompress(filtered_log)

  return list(log.Event.read_multiple_bytes(data)), data


def find_marker(value, path):
  if isinstance(value, dict):
    return [found for name, child in value.items() for found in find_marker(child, f"{path}.{name}")]
  elif isinstance(value, list):
    return [found for child in value for found in find_marker(child, path)]
  elif isinstance(value, (bytes, str)) and MARKER in str(value):
    return [path]
  else:
    return []


def get_frames(event):
  return [(frame.address, frame.src, frame.dat) for frame in getattr(event, event.which())]


def new_can(frames, name="can"):
  return log.Event.new_message(**{name: [{"address": address, "dat": dat, "src": src} for address, src, dat in frames]})


def new_car_params(brand, flags=0):
  return log.Event.new_message(carParams={"brand": brand, "carVin": VIN, "flags": flags})


class TestFrogPilotLogFilter(OpenpilotTestCase):
  def test_broken_messages(self):
    can = bytearray(new_can([(SHARED_ADDRESS, 0, MARKER.encode())]).to_bytes())
    can[can.index(MARKER.encode()) - 1] = 200  # the last byte of the pointer to the frame's data

    text = bytearray(log.Event.new_message(errorLogMessage=MARKER).to_bytes())
    text[text.index(MARKER.encode()) + len(MARKER)] = 200  # the byte that closes the text

    data = bytes(can + text) + log.Event.new_message(carState={}).to_bytes()
    filtered_log, _ = frogpilot_log_filter.filter_log(zstd.compress(data), None)

    assert [event.which() for event in log.Event.read_multiple_bytes(zstd.decompress(filtered_log))] == ["carState"]

  def test_error_lines(self):
    for line, kept in (
      (
        {"created": 1.5, "ctx": {"daemon": "camerad", "dongle_id": "id"}, "filename": "a.cc", "funcname": "a", "levelnum": 40, "lineno": 3, "msg": "words"},
        {"ctx": {"daemon": "camerad"}, "filename": "a.cc", "funcname": "a", "lineno": 3, "msg": "words"},
      ),
      (
        {"ctx": {"daemon": "card"}, "exc_info": TRACEBACK, "filename": "b.py", "funcName": "b", "host": "name", "lineno": 4, "msg": {"event": "words"}},
        {"ctx": {"daemon": "card"}, "exc_info": {"filename": "second.py", "funcName": "second", "lineno": 2}, "filename": "b.py", "funcName": "b", "lineno": 4},
      ),
    ):
      (event,), _ = filter_events([log.Event.new_message(errorLogMessage=json.dumps(line))])

      assert json.loads(event.errorLogMessage) == kept, line

  def test_every_message(self):
    events = {}
    for name in log.Event.schema.union_fields:
      events[name] = log.Event.new_message()
      fill(events[name], [name])

    events["carControl"].carControl.orientationNED = [1, 2, 3]

    car_params = events["carParams"].carParams
    car_params.carFw = [{"address": 1, "brand": "psa", "ecu": "hud", "fwVersion": MARKER}, {"address": 2, "brand": MARKER, "ecu": "abs", "fwVersion": MARKER},
                        {"address": 3, "ecu": "engine", "fwVersion": MARKER, "logging": True}]
    car_params.carVin = f"{MARKER}ZZZZZZ{MARKER}ZZZ"

    events["errorLogMessage"].errorLogMessage = json.dumps({"ctx": {"dongle_id": MARKER}, "msg": MARKER})

    toggles = {"level": {"number": 1, "text": MARKER}, "switch": True, "text": MARKER}
    events["frogpilotToggles"].frogpilotToggles.toggles = json.dumps(toggles)

    events["modelV2"].modelV2.laneLines = [{"y": [1], "z": [2]}]
    events["modelV2"].modelV2.position = {"x": [3], "xStd": [4]}

    events["procLog"].procLog.procs = [{"cmdline": [MARKER], "cpuSystem": 1, "cpuUser": 2, "memRss": 3, "name": MARKER, "pid": 4, "ppid": 5}]

    filtered_events, data = filter_events(events.values())

    filtered = {event.which(): event for event in filtered_events}

    assert filtered.keys() == frogpilot_log_filter.KEPT_MESSAGES
    assert list(filtered["carControl"].carControl.orientationNED) == [1, 2, 0]
    assert json.loads(filtered["frogpilotToggles"].frogpilotToggles.toggles) == {"level": {"number": 1}, "switch": True}

    car_fw = filtered["carParams"].carParams.carFw
    assert [(fw.address, str(fw.ecu), fw.logging) for fw in car_fw] == [(0, "hud", True), (2, "abs", False), (0, "engine", True)]

    model = filtered["modelV2"].modelV2
    assert (list(model.laneLines[0].y), list(model.laneLines[0].z)) == ([1], [])
    assert (list(model.position.x), list(model.position.xStd)) == ([3], [])

    process = filtered["procLog"].procLog.procs[0]
    assert (process.cpuSystem, process.cpuUser, process.memRss, process.pid, process.ppid) == (1, 2, 3, 4, 0)

    found = sorted(path for name, event in filtered.items() for path in find_marker(event.to_dict()[name], name))
    assert found == ["can.dat", "carParams.brand", "carParams.carFingerprint", "carParams.carFw.brand", "carParams.carFw.fwVersion", "carParams.carVin",
                     "deviceState.thermalZones.name", "initData.version", "managerState.processes.name", "selfdriveState.alertType", "sendcan.dat"]
    assert data.count(MARKER.encode()) == len(found)

  def test_git_commit(self):
    for remote, commit in (
      ("git@github.com:FrogAi/FrogPilot.git", "commit"),
      ("https://github.com/FROGAI/FrogPilot.git", "commit"),
      ("https://github.com/FrogAiFan/FrogPilot.git", ""),
    ):
      (init_data,), _ = filter_events([log.Event.new_message(initData={"gitCommit": "commit", "gitRemote": remote})])

      assert init_data.initData.gitCommit == commit, remote

  def test_known_car(self):
    for brand, flags, frames, filtered_data in (
      ("hyundai", 0, [(HYUNDAI_ADDRESS, 0, b"\x01")], [b"\x01"]),
      ("hyundai", HyundaiFlags.CANFD.value, [(HYUNDAI_ADDRESS, 0, b"\x01")], [b"\0"]),
      ("psa", 0, [(PSA_ADDRESS, 0, b"\xFF" * 6), (PSA_ADDRESS, 0, b"\xFF" * 9)], [b"\0\0\0\0\xFF\xFF", b"\0\0\0\0\xFF\xFF\xFF\0\0"]),
      ("psa", 0, [(PSA_ADDRESS, 0, b"\xFF" * 8), (PSA_ADDRESS, 0, b"FGHJK")], [bytes(8), bytes(5)]),
      ("tesla", 0, [(TESLA_ADDRESS, 0, b"\x01"), (TESLA_ADDRESS, 1, b"\x01"), (TESLA_ADDRESS, 129, b"\x01")], [b"\x01", b"\0", b"\0"]),
      ("toyota", 0, [(TOYOTA_ADDRESS, 0, b"\x01"), (0x7E8, 130, b"\x01"), (SHARED_ADDRESS, 2, b"\x01"), (SHARED_ADDRESS, 0, b"\x01FGHJK\x02"),
                     (CHRYSLER_ADDRESS, 0, b"FGHJ")], [b"\0", b"\0", b"\0", bytes(7), b"FGHJ"]),
    ):
      (can, car_params), _ = filter_events([new_can(frames), new_car_params(brand, flags)])

      assert get_frames(can) == [(address, src, dat) for (address, src, _), dat in zip(frames, filtered_data, strict=True)], (brand, filtered_data)
      assert car_params.carParams.carVin == "ABCDEFGH*K*******", (brand, filtered_data)

  def test_no_car_params(self):
    frames = [(SHARED_ADDRESS, 0, b"\x01"), (CHRYSLER_ADDRESS, 0, b"\x01"), (TOYOTA_ADDRESS, 0, b"\x01")]

    for last_CP, filtered_data in (
      (None, [b"\x01", b"\0", b"\0"]),
      (new_car_params("toyota").carParams, [b"\x01", b"\x01", b"\0"]),
    ):
      (can,), _ = filter_events([new_can(frames)], last_CP)

      assert [dat for _, _, dat in get_frames(can)] == filtered_data, filtered_data

  def test_unknown_car(self):
    frames = [(SHARED_ADDRESS, 0, b"\x01"), (CHRYSLER_ADDRESS, 0, b"\x01"), (PSA_ADDRESS, 0, b"\xFF" * 8), (TOYOTA_ADDRESS, 0, b"\x01")]

    picked_car = new_car_params("toyota")
    picked_car.carParams.fingerprintSource = "fixed"

    for car_params in (new_car_params("mock"), picked_car):
      (_, can, sendcan), _ = filter_events([car_params, new_can(frames), new_can(frames, "sendcan")])

      for event in (can, sendcan):
        assert [dat for _, _, dat in get_frames(event)] == [b"\x01", b"\0", bytes(8), b"\0"], (car_params.carParams.brand, event.which())
