#!/usr/bin/env python3
from cereal import car
from opendbc.can.parser import CANParser
from openpilot.selfdrive.car.interfaces import RadarInterfaceBase
from openpilot.selfdrive.car.tesla.values import DBC, TeslaFlags

RADAR_START_ADDR = 0x410
RADAR_MSG_COUNT = 80  # 40 points * 2 messages each

# HW1's Bosch radar, each point's A message is at 3 * its index past the start, and its B message right after
BOSCH_RADAR_START_ADDR = 0x310
BOSCH_RADAR_POINT_COUNT = 32
BOSCH_RADAR_FREQ = 10  # 9-12 Hz observed
# The radar takes about 5 s to start sending, but the camera sends this to it from the start
BOSCH_RADAR_CAN_ADDR = 0x199


def get_radar_can_parser(CP):
  if CP.flags & TeslaFlags.HW1:
    messages = [('TeslaRadarSguInfo', BOSCH_RADAR_FREQ)]
    point_count, freq = BOSCH_RADAR_POINT_COUNT, BOSCH_RADAR_FREQ
  else:
    messages = [('RadarStatus', 16)]
    point_count, freq = RADAR_MSG_COUNT // 2, 16

  for i in range(point_count):
    messages.extend([
      (f'RadarPoint{i}_A', freq),
      (f'RadarPoint{i}_B', freq),
    ])

  return CANParser(DBC[CP.carFingerprint]['radar'], messages, 1)


class RadarInterface(RadarInterfaceBase):
  def __init__(self, CP):
    super().__init__(CP)
    self.updated_messages = set()
    self.track_id = 0

    self.rcp = None if CP.radarUnavailable else get_radar_can_parser(CP)
    self.hw1 = bool(CP.flags & TeslaFlags.HW1)
    if self.hw1:
      self.point_count = BOSCH_RADAR_POINT_COUNT
      self.trigger_msg = BOSCH_RADAR_START_ADDR + 3 * (BOSCH_RADAR_POINT_COUNT - 1) + 1  # the last point's B message
    else:
      self.point_count = RADAR_MSG_COUNT // 2
      self.trigger_msg = RADAR_START_ADDR + RADAR_MSG_COUNT - 1

  def update(self, can_strings):
    if self.rcp is None:
      return super().update(None)

    vls = self.rcp.update_strings(can_strings)
    self.updated_messages.update(vls)

    if self.trigger_msg not in self.updated_messages:
      return None

    rr = self._update(self.updated_messages)
    self.updated_messages.clear()

    return rr

  def _update(self, updated_messages):
    ret = car.RadarData.new_message()

    errors = []
    if not self.rcp.can_valid:
      errors.append("canError")

    if self.hw1:
      radar_status = self.rcp.vl['TeslaRadarSguInfo']
      if radar_status['RADC_HWFail'] or radar_status['RADC_SensorDirty']:
        errors.append("fault")
    else:
      radar_status = self.rcp.vl['RadarStatus']
      if radar_status['shortTermUnavailable']:
        errors.append("radarUnavailableTemporary")
      if radar_status['sensorBlocked'] or radar_status['vehDynamicsError']:
        errors.append("fault")
    ret.errors = errors

    for i in range(self.point_count):
      msg_a = self.rcp.vl[f'RadarPoint{i}_A']
      msg_b = self.rcp.vl[f'RadarPoint{i}_B']

      # Make sure msg A and B are together
      if msg_a['Index'] != msg_b['Index2']:
        continue

      if not msg_a['Tracked']:
        if i in self.pts:
          del self.pts[i]
        continue

      if i not in self.pts:
        self.pts[i] = car.RadarData.RadarPoint.new_message()
        self.pts[i].trackId = self.track_id
        self.track_id += 1

      self.pts[i].dRel = msg_a['LongDist']
      self.pts[i].yRel = msg_a['LatDist']
      self.pts[i].vRel = msg_a['LongSpeed']
      self.pts[i].aRel = msg_a['LongAccel']
      self.pts[i].yvRel = msg_b['LatSpeed']
      self.pts[i].measured = bool(msg_a['Meas'])

    ret.points = list(self.pts.values())
    return ret
