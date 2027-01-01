from opendbc.can import CANPacker, CANParser
from opendbc.car import Bus, structs
from opendbc.car.car_helpers import interfaces
from opendbc.safety.tests.libsafety import libsafety_py


class SimulatedCar:
  def __init__(self, CP):
    self.nanos = 0

    self.signals = {}

    self.can = []

    self.CP = CP
    self.CI = interfaces[CP.carFingerprint](CP)

    self.packer = CANPacker(self.CI.can_parsers[Bus.pt].dbc_name)

    self.safety = libsafety_py.libsafety

    self.set_speed(0.)
    self.read()

  def blocked(self, commands):
    return [hex(address) for _, address, dat, bus in commands if not self.safety.safety_tx_hook(libsafety_py.make_CANPacket(address, bus, dat))]

  def control(self, accel=0., frogpilot_toggles=None, long_active=True, long_control_state="off", pitch=None, torque=0.):
    CC = structs.CarControl()
    CC.enabled = True
    CC.latActive = True

    CC.longActive = long_active

    CC.actuators.accel = accel
    CC.actuators.torque = torque

    CC.actuators.longControlState = long_control_state

    if pitch is not None:
      CC.orientationNED = [0., pitch, 0.]

    frame = self.CI.CC.frame
    self.actuators_output, sends = self.CI.apply(CC.as_reader(), self.nanos, frogpilot_toggles)

    return [(frame, *message) for message in sends]

  def decode(self, message):
    address, dat, bus = message[1:]

    parser = CANParser(self.CI.can_parsers[Bus.pt].dbc_name, [(address, float("nan"))], bus)
    parser.update([(1, [(address, dat, bus)])])

    return parser.vl[address]

  def read(self, silent_messages=()):
    self.nanos += 10_000_000

    self.can = []
    for parser in self.CI.can_parsers.values():
      for state in parser.message_states.values():
        if state.name not in silent_messages:
          self.can.append(self.packer.make_can_msg(state.name, parser.bus, self.signals.get(state.name, {})))

    return self.CI.update([(self.nanos, self.can)])

  def receive(self):
    self.safety.set_timer(self.nanos // 1000)

    for address, dat, bus in self.can:
      assert self.safety.safety_rx_hook(libsafety_py.make_CANPacket(address, bus, dat)), (self.CP.carFingerprint, hex(address))

  def run(self, frames, **controls):
    sent = []
    for _ in range(frames):
      self.read()

      sent += self.control(**controls)

    return sent

  def set_safety(self):
    self.safety.set_safety_hooks(self.CP.safetyConfigs[0].safetyModel.raw, self.CP.safetyConfigs[0].safetyParam)

  def set_signals(self, message, **signals):
    self.signals.setdefault(message, {}).update(signals)

  def set_speed(self, speed_kph):
    self.set_signals("WHEEL_SPEEDS", **{f"WHEEL_SPEED_{wheel}": speed_kph for wheel in ("FL", "FR", "RL", "RR")})
