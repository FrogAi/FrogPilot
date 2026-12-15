#!/usr/bin/env python3
from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.common.realtime import Priority, config_realtime_process
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.ldw import LaneDepartureWarning
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
import openpilot.cereal.messaging as messaging

from openpilot.frogpilot.common import frogpilot_toggles_reader


def main():
  config_realtime_process(6, Priority.CTRL_LOW)

  cloudlog.info("plannerd is waiting for CarParams")
  params = Params()
  CP = messaging.log_from_bytes(params.get("CarParams", block=True), car.CarParams)
  cloudlog.info("plannerd got CarParams: %s", CP.brand)

  ldw = LaneDepartureWarning()
  longitudinal_planner = LongitudinalPlanner(CP)
  pm = messaging.PubMaster(['longitudinalPlan', 'driverAssistance', 'frogpilotLongitudinalPlan'])
  sm = messaging.SubMaster(['carControl', 'carState', 'controlsState', 'frogpilotToggles', 'radarState', 'modelV2', 'selfdriveState', 'vehicleParameters'],
                           poll='modelV2', ignore_alive=['frogpilotToggles'], ignore_valid=['frogpilotToggles'])

  # FrogPilot variables
  toggles_reader = frogpilot_toggles_reader.FrogPilotTogglesReader(sm)

  while True:
    sm.update()

    # FrogPilot variables
    frogpilot_toggles = toggles_reader.update()

    if sm.updated['modelV2']:
      longitudinal_planner.update(sm, frogpilot_toggles)
      longitudinal_planner.publish(sm, pm)

      ldw.update(sm.frame, sm['modelV2'], sm['carState'], sm['carControl'])
      msg = messaging.new_message('driverAssistance')
      msg.valid = sm.all_checks()
      msg.driverAssistance.leftLaneDeparture = ldw.left
      msg.driverAssistance.rightLaneDeparture = ldw.right
      pm.send('driverAssistance', msg)

      # FrogPilot variables
      longitudinal_planner.frogpilot_longitudinal_planner.publish(sm, pm)


if __name__ == "__main__":
  main()
