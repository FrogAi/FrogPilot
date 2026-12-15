import time

import openpilot.cereal.messaging as messaging

from opendbc.can import CANPacker
from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.test import Mocker, OpenpilotTestCase
from openpilot.selfdrive.pandad import can_capnp_to_list, can_list_to_can_capnp

from openpilot.frogpilot.system import frogpilotd

LOCK = (0x750, bytes.fromhex("4005301100800000"), 0)

STEP = 0.125


class TestFrogPilotLockDoorsTimer(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.sent = []

    self.packer = CANPacker("toyota_nodsu_pt_generated")

    self.params = Params()
    self.params.put("CarParams", car.CarParams.new_message(brand="toyota").to_bytes(), block=True)
    self.params.put("LockDoorsTimer", 10.0, block=True)

    self.pm = messaging.PubMaster(["can", "deviceState", "driverStateV2", "frogpilotUIRequest", "pandaStates"])

    self.mocker = Mocker(self.addCleanup)

    self.clock = self.mocker.patch.object(time, "monotonic", return_value=1000.0)
    self.sub_sock = self.mocker.patch.object(messaging, "sub_sock", wraps=messaging.sub_sock)

    # A subscriber misses the first message from a new sender, as pandad does
    send = messaging.PubMaster.send

    def record(pm, service, dat):
      send(pm, service, dat)

      if service == "sendcan":
        self.sent.append((self.clock.return_value, *can_capnp_to_list([dat], msgtype="sendcan")[0][1]))

    self.mocker.patch.object(messaging.PubMaster, "send", record)

    self.process = frogpilotd.FrogPilotD()

  def is_pending(self):
    return self.params.get_bool("LockDoorsPending")

  def read_services(self):
    return {call.args[0] for call in self.sub_sock.call_args_list}

  def run_for(self, seconds, **state):
    start_time = self.clock.return_value

    self.sent.clear()

    for _ in range(round(seconds / STEP)):
      self.clock.return_value += STEP

      self.step(**state)

    for _, *messages in self.sent:
      assert messages == [LOCK]

    return [sent_time - start_time for sent_time, _ in self.sent]

  def save_timer(self, seconds):
    self.params.put("LockDoorsTimer", seconds, block=True)
    self.pm.send("frogpilotUIRequest", messaging.new_message("frogpilotUIRequest"))

  def step(self, brightness=0, doors=((),), ignition="", left_face=0.0, locked=None, panda_type="tres", right_face=0.0, right_wheel=0.0, silent=""):
    for open_doors in doors:
      can = [self.packer.make_can_msg("BODY_CONTROL_STATE", 0, dict.fromkeys(open_doors, 1))]

      if locked is not None:
        can.append(self.packer.make_can_msg("DOOR_LOCKS", 0, {"LOCK_STATUS": int(not locked)}))

      self.pm.send("can", can_list_to_can_capnp(can))

    device_state = messaging.new_message("deviceState")
    device_state.deviceState.screenBrightnessPercent = brightness

    driver_state = messaging.new_message("driverStateV2")
    driver_state.driverStateV2.leftDriverData.faceProb = left_face
    driver_state.driverStateV2.rightDriverData.faceProb = right_face
    driver_state.driverStateV2.wheelOnRightProb = right_wheel

    panda_states = messaging.new_message("pandaStates", 1)
    panda_states.pandaStates[0].pandaType = panda_type

    if ignition:
      setattr(panda_states.pandaStates[0], ignition, True)

    for service, msg in (("deviceState", device_state), ("driverStateV2", driver_state), ("pandaStates", panda_states)):
      if service != silent:
        self.pm.send(service, msg)

    self.process.step()

  def switch_off(self):
    self.run_for(1, ignition="ignitionLine")
    self.run_for(STEP)

    assert self.is_pending()

  def test_count_starts_over(self):
    for case, seconds, starts_over, state in (
      ("front left door", STEP, True, {"doors": [["DOOR_OPEN_FL"]]}),
      ("front right door", STEP, True, {"doors": [["DOOR_OPEN_FR"]]}),
      ("left driver", STEP, True, {"left_face": 0.71, "right_wheel": 0.49}),
      ("left driver, unsure", STEP, False, {"left_face": 0.69}),
      ("left passenger", STEP, False, {"left_face": 1.0, "right_wheel": 0.51}),
      ("no deviceState", 5, True, {"silent": "deviceState"}),
      ("no driverStateV2", 0.5, True, {"silent": "driverStateV2"}),
      ("open and closed again", STEP, True, {"doors": [["DOOR_OPEN_FL"], []]}),
      ("rear left door", STEP, True, {"doors": [["DOOR_OPEN_RL"]]}),
      ("rear right door", STEP, True, {"doors": [["DOOR_OPEN_RR"]]}),
      ("right driver", STEP, True, {"right_face": 0.71, "right_wheel": 0.51}),
      ("right passenger", STEP, False, {"right_face": 1.0, "right_wheel": 0.49}),
      ("screen", STEP, True, {"brightness": 1}),
    ):
      self.switch_off()

      if starts_over:
        first_lock = 10.0
      else:
        first_lock = 6.0 - seconds

      assert not self.run_for(4), case
      assert not self.run_for(seconds, **state), case
      assert self.run_for(20)[0] == first_lock, case

  def test_crash(self):
    self.params.put_bool("LockDoorsPending", True, block=True)

    frogpilotd.FrogPilotD()

    assert not self.is_pending()

  def test_door_opens_while_locking(self):
    self.switch_off()

    assert self.run_for(12.5) == [10.0, 11.0, 12.0]
    assert not self.run_for(STEP, doors=[["DOOR_OPEN_FL"]])
    assert self.run_for(14.875) == [10.0, 11.0, 12.0, 13.0, 14.0]
    assert self.is_pending()

    assert not self.run_for(20)
    assert not self.is_pending()

  def test_gives_up(self):
    for seconds, locks in ((15 * 60. - 10. - STEP, [10.0]), (15 * 60. - 10., [])):
      self.switch_off()

      self.clock.return_value += seconds - STEP
      self.run_for(STEP, doors=[["DOOR_OPEN_FL"]])

      assert self.run_for(20) == locks, seconds
      assert not self.is_pending(), seconds

  def test_locked(self):
    self.switch_off()

    assert self.run_for(10, locked=True) == [10.0]
    assert self.run_for(1, locked=False) == [1.0]
    assert self.is_pending()

    assert not self.run_for(20, locked=True)
    assert not self.is_pending()

  def test_never_waits(self):
    for case, seconds, state, state_after in (
      ("never on", 10.0, {}, {}),
      ("no pandaStates", 10.0, {"ignition": "ignitionLine"}, {"silent": "pandaStates"}),
      ("timer off", 0.0, {"ignition": "ignitionLine"}, {}),
      ("unknown panda", 10.0, {"ignition": "ignitionLine", "panda_type": "unknown"}, {}),
    ):
      self.process = frogpilotd.FrogPilotD()

      self.run_for(1, **state)
      self.save_timer(seconds)
      self.run_for(1, **state_after)
      self.save_timer(10.0)

      assert not self.run_for(20, **state_after), case
      assert not self.is_pending(), case
      assert not self.read_services() & {"can", "driverStateV2"}, case

  def test_quiet_car(self):
    for open_doors, locks in ((["DOOR_OPEN_FL"], 0), ([], 5)):
      self.switch_off()
      self.run_for(STEP, doors=[open_doors])

      assert len(self.run_for(20, doors=[])) == locks, open_doors

  def test_second_wait(self):
    self.switch_off()

    assert self.run_for(20, locked=True) == [10.0]

    # card.py sends while the car is on
    messaging.PubMaster(["sendcan"])

    self.switch_off()

    assert not self.run_for(20, doors=[])
    assert self.run_for(20) == [10.0, 11.0, 12.0, 13.0, 14.0]

  def test_sender_until_locking(self):
    card = messaging.PubMaster(["sendcan"])

    self.switch_off()
    self.run_for(9)

    card.sock["sendcan"].send(b"can")

  def test_stops(self):
    for case, state in (("ignitionCan", {"ignition": "ignitionCan"}), ("ignitionLine", {"ignition": "ignitionLine"}), ("timer off", {})):
      self.switch_off()

      assert self.run_for(10.5) == [10.0], case

      if case == "timer off":
        self.save_timer(0.0)

      self.run_for(STEP, **state)

      assert not self.is_pending(), case
      assert not self.run_for(20, **state), case
