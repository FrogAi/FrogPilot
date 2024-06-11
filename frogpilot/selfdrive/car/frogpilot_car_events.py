import cereal.messaging as messaging

from cereal import car, custom
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.car.gm.values import GMFlags
from openpilot.selfdrive.car.honda.values import HondaFlags
from openpilot.selfdrive.car.psa.values import CAR as PSA

from openpilot.frogpilot.common import frogpilot_variables
from openpilot.frogpilot.selfdrive.controls.lib.frogpilot_events import FrogPilotEvents

EventName = custom.FrogPilotOnroadEvent.OnroadEvent.EventName


class FrogPilotCarEvents:
  def __init__(self, CP: car.CarParams):
    self.engaged_with_cruise = False

    self.pedal_fault_frames = 0

    self.has_honda_pedal = CP.carName == "honda" and CP.flags & HondaFlags.HAS_PEDAL
    self.has_pedal_long = CP.carName == "gm" and CP.flags & GMFlags.PEDAL_LONG

    self.is_peugeot_508 = CP.carFingerprint == PSA.PSA_PEUGEOT_508

    self.CP = CP

  def update(self, FPCS: custom.FrogPilotCarState, CS: car.CarState, enabled: bool, long_active: bool, sm: messaging.SubMaster):
    events = FrogPilotEvents()

    # A good pedal reports a fault for 1 to 2 seconds with the ignition off, when the panda is in another safety mode
    if FPCS.pedalFaulted and sm["pandaStates"][0].safetyModel == self.CP.safetyConfigs[0].safetyModel:
      self.pedal_fault_frames += 1
    else:
      self.pedal_fault_frames = 0

    if self.pedal_fault_frames * DT_CTRL >= frogpilot_variables.PEDAL_FAULT_DELAY:
      events.add(EventName.pedalFault)

    # openpilot turns the car's own cruise off, so nothing it sends lets go of Brake Hold
    if self.has_honda_pedal and CS.brakeHoldActive:
      events.add(EventName.pedalBrakeHold)

    if self.has_pedal_long:
      # Plain D has too little regen for the pedal to slow the car with
      if CS.gearShifter == car.CarState.GearShifter.drive and not FPCS.singlePedalMode:
        events.add(EventName.brakingUnavailable)

      if long_active and CS.vEgo > frogpilot_variables.REGEN_LIMITED_MIN_SPEED:
        slows_too_little = CS.aEgo - sm["longitudinalPlan"].aTarget > frogpilot_variables.REGEN_LIMITED_MARGIN

        if slows_too_little and sm["carOutput"].actuatorsOutput.gas <= 0.001:
          events.add(EventName.regenLimited)

    # openpilot can't turn this car's cruise off
    if self.is_peugeot_508:
      self.engaged_with_cruise = CS.cruiseState.enabled and (enabled or self.engaged_with_cruise)

      if not enabled and self.engaged_with_cruise:
        events.add(EventName.cruiseStillOn)

    return events
