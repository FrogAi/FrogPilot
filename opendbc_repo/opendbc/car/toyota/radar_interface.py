#!/usr/bin/env python3
from opendbc.can import CANParser
from opendbc.car import Bus
from opendbc.car.structs import RadarData
from opendbc.car.toyota.values import DBC, TSS2_CAR, RADAR_ACC_CAR
from opendbc.car.interfaces import RadarInterfaceBase


def _create_radar_can_parser(car_fingerprint, use_ars510=False):
  if use_ars510:
    # Continental ARS510: the target the radar's own ACC follows (50 Hz), the radar's cycle clock and its fault flag
    messages = [('ACC_TARGET_1', 50), ('ACC_TARGET_2', 50), ('ACC_TARGET_3', 50), ('EVENT_STATE', float('nan'))]
    return CANParser(DBC[car_fingerprint][Bus.radar], messages, 1)
  if car_fingerprint in TSS2_CAR:
    RADAR_A_MSGS = list(range(0x180, 0x190))
    RADAR_B_MSGS = list(range(0x190, 0x1a0))
  else:
    RADAR_A_MSGS = list(range(0x210, 0x220))
    RADAR_B_MSGS = list(range(0x220, 0x230))

  msg_a_n = len(RADAR_A_MSGS)
  msg_b_n = len(RADAR_B_MSGS)
  messages = list(zip(RADAR_A_MSGS + RADAR_B_MSGS, [20] * (msg_a_n + msg_b_n), strict=True))

  return CANParser(DBC[car_fingerprint][Bus.radar], messages, 1)


class RadarInterface(RadarInterfaceBase):
  def __init__(self, CP):
    super().__init__(CP)
    self.track_id = 0

    # radar-ACC cars (RAV4 2022-25, C-HR, Yaris) have a Continental ARS510: its ACC target becomes the one point
    self.use_ars510 = CP.carFingerprint in RADAR_ACC_CAR
    if self.use_ars510:
      self.RADAR_A_MSGS = []
      self.RADAR_B_MSGS = [0x239]
    elif CP.carFingerprint in TSS2_CAR:
      self.RADAR_A_MSGS = list(range(0x180, 0x190))
      self.RADAR_B_MSGS = list(range(0x190, 0x1a0))
    else:
      self.RADAR_A_MSGS = list(range(0x210, 0x220))
      self.RADAR_B_MSGS = list(range(0x220, 0x230))

    self.valid_cnt = {key: 0 for key in self.RADAR_A_MSGS}

    self.rcp = None if CP.radarUnavailable else _create_radar_can_parser(CP.carFingerprint, self.use_ars510)
    self.trigger_msg = self.RADAR_B_MSGS[-1]
    self.ars510_cycle = 0
    self.ars510_fault_cycles = 0
    self.ars510_target_id = None  # the radar's TARGET_ID of the published track, to tell a new target from the same one
    self.updated_messages = set()

  def update(self, can_strings):
    if self.rcp is None:
      return super().update(None)

    vls = self.rcp.update(can_strings)
    self.updated_messages.update(vls)

    if self.use_ars510:
      # ACC_TARGET_3 (0x239), the last of the ACC target frames, carries the radar's cycle clock
      if 0x239 not in self.updated_messages:
        return None
      updated, self.updated_messages = self.updated_messages, set()
      return self._update_ars510(updated)

    if self.trigger_msg not in self.updated_messages:
      return None

    rr = self._update(self.updated_messages)
    self.updated_messages.clear()

    return rr

  def _update_ars510(self, updated_messages):
    if 0x196 in updated_messages:
      # RADAR_FAULT is held while the radar declares itself blocked, and set on one cycle at power-up
      self.ars510_fault_cycles = self.ars510_fault_cycles + 1 if self.rcp.vl['EVENT_STATE']['RADAR_FAULT'] else 0

    # the ACC target frames repeat at 50 Hz; publish once per radar cycle (16.7 Hz), when the radar's clock advances
    cycle = self.rcp.vl['ACC_TARGET_3']['TIMESTAMP']
    if cycle == self.ars510_cycle:
      return None
    if self.rcp.can_valid and not {0x235, 0x237} <= updated_messages:
      return None  # wait for this cycle's ACC_TARGET_1 / 2; they repeat every 20 ms
    self.ars510_cycle = cycle

    ret = RadarData()
    points = []
    if not self.rcp.can_valid:
      ret.errors.canError = True
    elif self.ars510_fault_cycles >= 2:
      ret.errors.radarUnavailableTemporary = True
    else:
      points = self._ars510_points()
      ret.points = points
    if not points:
      self.ars510_target_id = None
    return ret

  def _ars510_points(self):
    target, position = self.rcp.vl["ACC_TARGET_1"], self.rcp.vl["ACC_TARGET_2"]
    if not (target["STATE"] == 5 and position["PRESENT"]):  # 1 = idle, with every field zero
      return []
    # a new track for a new target or after a cycle without one; the radar's 6-bit TARGET_ID is reused
    if int(target["TARGET_ID"]) != self.ars510_target_id:
      self.ars510_target_id = int(target["TARGET_ID"])
      self.track_id += 1
    pt = RadarData.RadarPoint()
    pt.trackId = self.track_id
    pt.dRel = position["LONG_DIST"]
    pt.yRel = position["LAT_DIST"]
    pt.vRel = target["REL_SPEED"]
    pt.aRel = float('nan')
    pt.yvRel = float('nan')
    pt.measured = True
    return [pt]

  def _update(self, updated_messages):
    ret = RadarData()
    if not self.rcp.can_valid:
      ret.errors.canError = True

    for ii in sorted(updated_messages):
      if ii in self.RADAR_A_MSGS:
        cpt = self.rcp.vl[ii]

        if cpt['LONG_DIST'] >= 255 or cpt['NEW_TRACK']:
          self.valid_cnt[ii] = 0    # reset counter
        if cpt['VALID'] and cpt['LONG_DIST'] < 255:
          self.valid_cnt[ii] += 1
        else:
          self.valid_cnt[ii] = max(self.valid_cnt[ii] - 1, 0)

        score = self.rcp.vl[ii+16]['SCORE']
        # print ii, self.valid_cnt[ii], score, cpt['VALID'], cpt['LONG_DIST'], cpt['LAT_DIST']

        # radar point only valid if it's a valid measurement and score is above 50
        if cpt['VALID'] or (score > 50 and cpt['LONG_DIST'] < 255 and self.valid_cnt[ii] > 0):
          if ii not in self.pts or cpt['NEW_TRACK']:
            self.pts[ii] = RadarData.RadarPoint()
            self.pts[ii].trackId = self.track_id
            self.track_id += 1
          self.pts[ii].dRel = cpt['LONG_DIST']  # from front of car
          self.pts[ii].yRel = -cpt['LAT_DIST']  # in car frame's y axis, left is positive
          self.pts[ii].vRel = cpt['REL_SPEED']
          self.pts[ii].aRel = float('nan')
          self.pts[ii].yvRel = float('nan')
          self.pts[ii].measured = bool(cpt['VALID'])
        else:
          if ii in self.pts:
            del self.pts[ii]

    ret.points = list(self.pts.values())
    return ret
