import itertools

import cereal.messaging as messaging

from cereal import car
from opendbc.can.packer import CANPacker
from opendbc.can.parser import CANParser
from openpilot.selfdrive.car.car_helpers import interfaces
from openpilot.selfdrive.pandad import can_list_to_can_capnp
from panda.tests.libpanda import libpanda_py


class SimulatedCar:
  def __init__(self, CP, bus=0):
    self.nanos = 0

    self.signals = {}

    self.can = []

    self.bus = bus

    self.pedal_counter = itertools.cycle(range(16))

    self.CC = car.CarControl.new_message()

    self.CP = CP

    CarInterface, CarController, CarState = interfaces[CP.carFingerprint]

    self.CI = CarInterface(CP, CarController, CarState)

    self.packer = CANPacker(self.CI.cp.dbc_name)

    self.safety = libpanda_py.libpanda

    self.set_speed(0.)
    self.read()

  def blocked(self, commands):
    return [hex(address) for _, address, dat, bus in commands if not self.safety.safety_tx_hook(libpanda_py.make_CANPacket(address, bus, dat))]

  def control(self, accel=0., frogpilot_toggles=None, long_active=True, long_control_state="off", pitch=None, steer=0.):
    CC = car.CarControl.new_message()
    CC.enabled = True
    CC.latActive = True

    CC.longActive = long_active

    CC.actuators.accel = accel
    CC.actuators.steer = steer

    CC.actuators.longControlState = long_control_state

    if pitch is not None:
      CC.orientationNED = [0., pitch, 0.]

    frame = self.CI.CC.frame
    self.actuators_output, sends = self.CI.apply(CC.as_reader(), 0, frogpilot_toggles)

    return [(frame, address, dat, bus) for address, _, dat, bus in sends]

  def decode(self, message):
    address, dat, bus = message[1:]

    parser = CANParser(self.CI.cp.dbc_name, [(address, 0)], bus)
    parser.update_strings([can_list_to_can_capnp([[address, 0, dat, bus]])])

    return parser.vl[address]

  def read(self, other_messages=(), silent_messages=()):
    self.nanos += 10_000_000

    self.set_signals("GAS_SENSOR", COUNTER_PEDAL=next(self.pedal_counter))

    parsers = [(self.CI.cp, self.bus), (self.CI.cp_cam, 2)]
    if self.CI.cp_body is not None:
      parsers.append((self.CI.cp_body, 1))

    self.can = list(other_messages)
    for parser, bus in parsers:
      for name in parser.vl:
        if isinstance(name, str) and name not in silent_messages:
          self.can.append(self.packer.make_can_msg(name, bus, self.signals.get(name, {})))

    message = messaging.new_message("can", len(self.can), logMonoTime=self.nanos)
    message.can = [{"address": address, "dat": dat, "src": bus} for address, _, dat, bus in self.can]

    return self.CI.update(self.CC, [message.to_bytes()])

  def receive(self):
    self.safety.set_timer(self.nanos // 1000)

    for address, _, dat, bus in self.can:
      assert self.safety.safety_rx_hook(libpanda_py.make_CANPacket(address, bus, dat)), (self.CP.carFingerprint, hex(address))

  def run(self, frames, **controls):
    sent = []
    for _ in range(frames):
      self.read()

      sent += self.control(**controls)

    return sent

  def set_safety(self):
    self.safety.set_safety_hooks(self.CP.safetyConfigs[0].safetyModel.raw, self.CP.safetyConfigs[0].safetyParam)
    self.safety.init_tests()

  def set_signals(self, message, **signals):
    self.signals.setdefault(message, {}).update(signals)

  def set_speed(self, speed_kph):
    self.set_signals("WHEEL_SPEEDS", **{f"WHEEL_SPEED_{wheel}": speed_kph for wheel in ("FL", "FR", "RL", "RR")})
