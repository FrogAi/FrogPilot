import cereal.messaging as messaging

from cereal import car, log
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.test.process_replay import replay_process_with_name
from openpilot.selfdrive.car.toyota.values import CAR as TOYOTA
from openpilot.selfdrive.controls.radard import RadarD, get_lead


class TestLeads:
  def test_radar_fault(self):
    # if there's no radar-related can traffic, radard should either not respond or respond with an error
    # this is tightly coupled with underlying car radar_interface implementation, but it's a good sanity check
    def single_iter_pkg():
      # single iter package, with meaningless cans and empty carState/modelV2
      msgs = []
      for _ in range(5):
        can = messaging.new_message("can", 1)
        cs = messaging.new_message("carState")
        msgs.append(can.as_reader())
        msgs.append(cs.as_reader())
      model = messaging.new_message("modelV2")
      msgs.append(model.as_reader())

      return msgs

    msgs = [m for _ in range(3) for m in single_iter_pkg()]
    out = replay_process_with_name("radard", msgs, fingerprint=TOYOTA.TOYOTA_COROLLA_TSS2)
    states = [m for m in out if m.which() == "radarState"]
    failures = [not state.valid and len(state.radarState.radarErrors) for state in states]

    assert len(states) == 0 or all(failures)

  def test_radar_error_validity(self, mocker):
    sm = messaging.SubMaster(["carState", "modelV2"])
    mocker.patch.object(sm, "all_checks", return_value=True)

    for error, valid in (("canError", False), ("fault", True)):
      radard = RadarD(DT_MDL)
      radard.update(sm, car.RadarData.new_message(errors=[error]))

      assert radard.radar_state_valid == valid, error
      assert list(radard.radar_state.radarErrors) == [error]

  def test_vision_lead_acceleration(self):
    lead_msg = log.ModelDataV2.LeadDataV3.new_message(a=[-1.5], prob=0.9, v=[10.0], x=[20.0], y=[0.0])

    assert get_lead(15.0, True, {}, lead_msg, 15.0, 0.9)["aLeadK"] == -1.5

  def test_brief_lead_dropout(self):
    radard = RadarD(DT_MDL)
    sm = messaging.SubMaster(["carState", "modelV2"])

    # A lead is found at once, and one that's gone is dropped on the third frame without it
    for frame, (prob, status) in enumerate(((0.9, True), (0.0, True), (0.0, True), (0.0, False))):
      model = messaging.new_message("modelV2")
      for lead in model.modelV2.init("leadsV3", 2):
        lead.a, lead.v, lead.x, lead.y = [0.0], [10.0], [20.0], [0.0]
        lead.prob = prob

      sm.update_msgs(frame * DT_MDL, [messaging.new_message("carState").as_reader(), model.as_reader()])
      radard.update(sm, None)

      assert radard.radar_state.leadOne.status == radard.radar_state.leadTwo.status == status, frame
