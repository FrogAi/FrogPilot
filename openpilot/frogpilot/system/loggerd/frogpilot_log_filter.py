import capnp
import json
import re
import zstandard as zstd

from contextlib import suppress

from opendbc.car.hyundai.values import HyundaiFlags
from openpilot.cereal import log
from openpilot.common.utils import LOG_COMPRESSION_LEVEL

FILTER_VERSION = 1  # goes up with every change to what's taken out

CAN_MESSAGES = {"can", "sendcan"}

# Every error call in these was read, and none holds private words. Read them again with each new openpilot, since a new one's words go along too
ERROR_WORDS_PROCESSES = {"camerad", "modeld", "selfdrived"}

FROGAI_REMOTE_PREFIXES = ("git@github.com:frogai/", "https://github.com/frogai/")

# An older version sends every field it doesn't know, so new private data goes in a message that isn't here
KEPT_MESSAGES = {"accelerometer", "can", "carControl", "carOutput", "carParams", "carState", "chestnutState", "controlsState", "deviceState", "errorLogMessage",
                 "extrinsicsCalibration", "frogpilotCarState", "frogpilotLongitudinalPlan", "frogpilotOnroadEvents", "frogpilotToggles", "initData",
                 "lateralDelay", "lateralTorqueParameters", "longitudinalPlan", "managerState", "modelV2", "onroadEvents", "opgmCarState", "pandaStates",
                 "peripheralState", "procLog", "radarState", "realfastCarState", "selfdriveState", "sendcan", "sentinel", "vehicleParameters"}

# An address with a bus is private only there. A brand with no known address stays in as empty, since every row counts for one that's missing
PRIVATE_ADDRESSES: dict[str, set] = {
  "body": set(),
  "byd": {0x2B6},  # clock
  "chrysler": {0x350,  # clock
               0x358,  # heading
               0x4D3,  # serial numbers
               0x3E0},  # VIN
  "ford": {0x211, 0x212, 0x215, 0x27F, 0x306, 0x307, 0x308, 0x32B, 0x3F3, 0x3F4, 0x3F5, 0x3F8, 0x44C, 0x473,  # charging
           0x84, 0x472,  # clock
           0x450,  # driver camera
           0x3E0, 0x3E2, 0x3E5, 0x3EB, 0x3EE,  # driver profiles
           0x21E, 0x22F, 0x462, 0x463, 0x464, 0x465, 0x466, 0x467, 0x478, 0x47E,  # GPS
           0x178,  # height, from the air pressure
           0x41, 0x42, 0x47, 0x48, 0x49, 0x331, 0x332, 0x333,  # keys
           0x2FD,  # language
           0x41A,  # outside temperature
           0x38D,  # passwords
           0x22E,  # road ahead
           0x8, 0x105, 0x10A, 0x10F, 0x1A4, 0x452, 0x453, 0x454,  # serial numbers
           0x5, 0x6, 0x40A, 0x6FA, 0x6FB},  # VIN
  "gm": {0x135, 0x263,  # clock
         (0x142, 1), (0x144, 1), (0x146, 1),  # driver camera
         0x137, 0x260, 0x261, 0x262, 0x264, 0x265, 0x32A,  # GPS
         0x303,  # outside temperature
         0x486, 0x487, 0x488,  # passwords
         0x604, 0x605, 0x606, 0x607, 0x608, 0x609, 0x60A, 0x60B, 0x60C,  # road ahead
         0x160, 0x490, 0x600, 0x601, 0x602, 0x603,  # serial numbers
         0x4E1, 0x514, 0x64B,  # VIN
         0x483, 0x484, 0x485},  # Wi-Fi names
  "honda": {0x510, 0x511, 0x5A5,  # serial numbers
            0x40C, 0x651},  # VIN
  "hyundai": {0x272, 0x371, 0x4EB, 0x4F0, 0x5E2,  # clock, but 0x371 only with CAN FD
              0x270, 0x273, 0x274, 0x2D2, 0x332, 0x333, 0x374,  # GPS
              0x522,  # keys
              0x44, 0x492, 0x520,  # outside temperature
              0x523, 0x587, 0x5D3, 0x5D4,  # radio and phone
              0x5FA,  # seats
              0x4A, 0x401, 0x408, 0x40C, 0x444, 0x476, 0x477, 0x495, 0x496, 0x50E, 0x53B, 0x568, 0x5A1, 0x5FB, 0x5FC,  # serial numbers
              0x81, 0x412,  # time parked or driven
              0x301},  # VIN
  "mazda": {0x420,  # outside temperature
            0x439,  # reason not known
            0x438, 0x454,  # serial numbers
            0x40A},  # VIN
  "mg": set(),
  "nissan": set(),
  "psa": {0x72, 0xA8,  # keys
          0x68D,  # serial numbers
          0x552,  # time parked or driven
          0x492, 0x4B2},  # VIN
  "rivian": {0x342, 0x344, 0x349, 0x34B,  # GPS
             0x315,  # outside temperature
             0x668,  # seats
             (0x501, 0), (0x501, 2)},  # serial numbers
  "subaru": {0x6B1,  # clock
             0x6A1, 0x6BC},  # GPS
  "tesla": {0x318, 0x528,  # clock
            0x398,  # equipment and country
            0x4F, 0x68, 0x2F8, 0x3D8, 0x3D9,  # GPS
            0x246,  # heading
            0x283,  # outside temperature
            (0x338, 0), (0x338, 2),  # radio and phone
            0x324, 0x3B9,  # reason not known
            0x238, 0x2B8, 0x2C8, 0x2D8, 0x2E8, 0x309, 0x3C8,  # road ahead
            0x3B3, 0x554,  # serial numbers
            (0x2B9, 1), 0x405},  # VIN
  "toyota": {0x413, 0x435,  # clock
             0x3D2, 0x675, 0x676,  # GPS
             0x3A5,  # heading
             0x3E0, 0x434,  # language
             0x380, 0x3B0,  # outside temperature
             0x384, 0x386, 0x3E6, 0x3E7, 0x3E8, 0x3E9,  # road ahead
             0x389, 0x38F,  # screen touches
             0x3AE, 0x4AD,  # serial numbers
             0x63B,  # time parked or driven
             0x580, 0x581, 0x582},  # VIN
  "volkswagen": {0x378, 0x37B, 0x3A2, 0x464, 0x6B2, 0x1A5555B8, 0x1A555628,  # clock and GPS
                 0x488, 0x588, 0x640,  # height, from the air pressure
                 0x392, 0x494, 0x551, 0x590,  # keys
                 0x643,  # language
                 0x420, 0x5E0, 0x5E1,  # outside temperature
                 0x481,  # radio and phone
                 0x36F, 0x374, 0x486,  # reason not known
                 0x3A1, 0x462, 0x463, 0x530,  # road ahead
                 0x647, 0x6B7,  # time parked or driven
                 0x5D2, 0x6B4},  # VIN
}

# The bits that stay of an address, on that brand's own cars. An address here has to be in PRIVATE_ADDRESSES too: add or remove it in both
USEFUL_BITS = {
  "gm": {
    0x135: bytes.fromhex("FF 00 00 00 00 00 00 00"),  # the gear and the ESP button
  },
  "psa": {
    0x552: bytes.fromhex("00 00 00 00 FF FF FF 00"),  # the odometer
  },
  "tesla": {
    0x318: bytes.fromhex("80 F0 C0 E0 E0 C0 FF FF"),  # the doors and turn signals
  },
  "volkswagen": {
    0x6B7: bytes.fromhex("FF FF 0F 00 00 00 00 00"),  # the odometer
  },
}

TRACEBACK_PLACE_PATTERN = re.compile(r'^  File ".*?([^/"]+)", line (\d+), in (\S+)$', re.MULTILINE)

VIN_PIECE_LENGTH = 5  # characters in a row


def copy_event(event, which, message):
  return log.Event.new_message(logMonoTime=event.logMonoTime, valid=event.valid, **{which: message})


def filter_error_line(line):
  kept = {field: line[field] for field in ("filename", "funcName", "funcname", "lineno") if field in line}

  if "daemon" in line["ctx"]:
    kept["ctx"] = {"daemon": line["ctx"]["daemon"]}

    if line["ctx"]["daemon"] in ERROR_WORDS_PROCESSES:
      kept["msg"] = line["msg"]

  places = TRACEBACK_PLACE_PATTERN.findall(line.get("exc_info", ""))

  if places:
    filename, lineno, function = places[-1]
    kept["exc_info"] = {"filename": filename, "funcName": function, "lineno": int(lineno)}

  return kept


def filter_event(event, message, private_addresses):
  which = event.which()

  if which in CAN_MESSAGES:
    zero_private_frames(message, private_addresses)
  elif which == "carControl":
    if len(message.orientationNED) > 2:
      message.orientationNED[2] = 0
  elif which == "carParams":
    car_fw = []
    for fw in message.carFw:
      if fw.brand == "psa" or fw.logging:
        car_fw.append({"ecu": fw.ecu, "logging": True})
      else:
        car_fw.append(fw.to_dict())

    message.carFw = car_fw
    message.carVin = message.carVin[:8] + "*" * len(message.carVin[8:9]) + message.carVin[9:10] + "*" * len(message.carVin[10:])
  elif which == "deviceState":
    message.carBatteryCapacityUwh = 0
    message.lastAthenaPingTime = 0
    message.init("networkInfo")
    message.networkMetered = False
    message.init("networkStats")
    message.networkStrength = "unknown"
    message.networkType = "none"
    message.offroadPowerUsageUwh = 0
    message.screenBrightnessPercent = 0
    message.init("usbState")
  elif which == "errorLogMessage":
    event.errorLogMessage = json.dumps(filter_error_line(json.loads(message)))
  elif which == "frogpilotToggles":
    message.toggles = json.dumps(keep_numbers(json.loads(message.toggles)))
  elif which == "initData":
    kept = {"deviceType": message.deviceType, "version": message.version}
    if message.gitRemote.lower().startswith(FROGAI_REMOTE_PREFIXES):
      kept["gitCommit"] = message.gitCommit

    return copy_event(event, which, kept)
  elif which == "modelV2":
    message.acceleration.z = []
    message.orientation.z = []
    message.orientationRate.x = []
    message.orientationRate.y = []
    message.position.xStd = []
    message.position.yStd = []
    message.position.zStd = []
    message.rawPredictions = b""
    message.velocity.y = []
    message.velocity.z = []

    for line in [*message.laneLines, *message.roadEdges]:
      line.z = []
  elif which == "procLog":
    procs = [{"cpuSystem": proc.cpuSystem, "cpuUser": proc.cpuUser, "memRss": proc.memRss, "pid": proc.pid} for proc in message.procs]

    return copy_event(event, which, {"procs": procs})
  elif which == "selfdriveState":
    message.alertText1 = ""
    message.alertText2 = ""

  return event


def filter_log(packed_log, CP):
  data = zstd.ZstdDecompressor().stream_reader(packed_log).read()

  if CP is None:
    CP = next((message for _, message in read_events(data, {"carParams"})), None)

  private_addresses = get_private_addresses(CP, data)

  filtered_data = b"".join(filter_event(event, message, private_addresses).to_bytes() for event, message in read_events(data, KEPT_MESSAGES))

  return zstd.compress(filtered_data, LOG_COMPRESSION_LEVEL), CP


def get_private_addresses(CP, data):
  # each address with the bits of it that stay. Someone picked a "fixed" car by hand, so its brand can be wrong
  if CP is None or CP.brand not in PRIVATE_ADDRESSES or CP.fingerprintSource == "fixed":
    addresses = dict.fromkeys(set().union(*PRIVATE_ADDRESSES.values()), b"")
  else:
    addresses = dict.fromkeys(PRIVATE_ADDRESSES[CP.brand], b"") | USEFUL_BITS.get(CP.brand, {})

    if CP.brand == "hyundai" and not CP.flags & HyundaiFlags.CANFD:
      del addresses[0x371]  # the gas pedal

  if CP is not None and CP.carVin.strip("0"):
    vin_pattern = re.compile("|".join(CP.carVin[i:i + VIN_PIECE_LENGTH] for i in range(len(CP.carVin) - VIN_PIECE_LENGTH + 1)).encode())

    for event, frames in read_events(data, CAN_MESSAGES):
      # searching the whole message first is only for speed
      if vin_pattern.search(event.to_bytes()):
        addresses.update((frame.address, b"") for frame in frames if vin_pattern.search(frame.dat))

  return addresses


def is_private(frame, private_addresses):
  address = frame.address

  is_diagnostic = 0x700 <= address <= 0x7FF or 0x18DA0000 <= address <= 0x18DBFFFF

  # a frame that openpilot sent or the panda passed on has 128 added to its bus, and a refused one 192
  return is_diagnostic or address in private_addresses or (address, frame.src % 64) in private_addresses


def keep_numbers(values):
  kept = {}
  for key, value in values.items():
    if isinstance(value, dict):
      kept[key] = keep_numbers(value)
    elif isinstance(value, (bool, float, int)):
      kept[key] = value

  return kept


def read_events(data, names):
  # a log can break off, and a message in it can be broken or of an unknown type
  with suppress(capnp.KjException):
    for event in log.Event.read_multiple_bytes(data):
      # quicker than suppress, which counts here, since a minute's log holds about 100,000 messages
      try:
        if event.which() in names:
          # pycapnp ends the program on broken text that it reads from the log itself, and on a broken pointer in as_builder().
          # This copy raises an ordinary error for both
          builder = capnp._MallocMessageBuilder()
          builder.get_root_as_any().set(event._parent.get_root_as_any())
          event = builder.get_root(log.Event)

          yield event, getattr(event, event.which())
      except capnp.KjException:
        continue


def zero_private_frames(frames, private_addresses):
  for frame in frames:
    if is_private(frame, private_addresses):
      useful_bits = private_addresses.get(frame.address, b"").ljust(len(frame.dat), b"\0")
      frame.dat = bytes(byte & bits for byte, bits in zip(frame.dat, useful_bits, strict=False))
