#!/usr/bin/env python3
from cereal import car
from openpilot.common.params import Params
from openpilot.common.realtime import Priority, config_realtime_process
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
import cereal.messaging as messaging

from openpilot.frogpilot.common import frogpilot_toggles_reader

def publish_ui_plan(sm, pm):
  ui_send = messaging.new_message('uiPlan')
  ui_send.valid = sm.all_checks(service_list=['carState', 'controlsState', 'modelV2'])
  uiPlan = ui_send.uiPlan
  uiPlan.frameId = sm['modelV2'].frameId
  uiPlan.position.x = list(sm['modelV2'].position.x)
  uiPlan.position.y = list(sm['modelV2'].position.y)
  uiPlan.position.z = list(sm['modelV2'].position.z)
  uiPlan.accel = list(sm['modelV2'].acceleration.x)
  pm.send('uiPlan', ui_send)

def plannerd_thread():
  config_realtime_process(6, Priority.CTRL_LOW)

  cloudlog.info("plannerd is waiting for CarParams")
  params = Params()
  with car.CarParams.from_bytes(params.get("CarParams", block=True)) as msg:
    CP = msg
  cloudlog.info("plannerd got CarParams: %s", CP.carName)

  longitudinal_planner = LongitudinalPlanner(CP)
  pm = messaging.PubMaster(['frogpilotLongitudinalPlan', 'longitudinalPlan', 'uiPlan'])
  sm = messaging.SubMaster(['carControl', 'carState', 'controlsState', 'frogpilotToggles', 'liveParameters', 'radarState', 'modelV2'],
                           poll='modelV2', ignore_avg_freq=['radarState'])

  # FrogPilot variables
  toggles_reader = frogpilot_toggles_reader.FrogPilotTogglesReader(sm)

  while True:
    sm.update()

    # FrogPilot variables
    frogpilot_toggles = toggles_reader.update()

    if sm.updated['modelV2']:
      longitudinal_planner.update(sm, frogpilot_toggles)
      longitudinal_planner.publish(sm, pm)
      publish_ui_plan(sm, pm)

      # FrogPilot variables
      longitudinal_planner.frogpilot_longitudinal_planner.publish(sm, pm)

def main():
  plannerd_thread()


if __name__ == "__main__":
  main()
