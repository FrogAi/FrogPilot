import cereal.messaging as messaging


class FrogPilotLongitudinalPlanner:
  def update(self, jerk_factor, max_acceleration, min_acceleration, sm, t_follow, v_cruise, frogpilot_toggles):
    self.jerk_factor = jerk_factor
    self.max_acceleration = max_acceleration
    self.min_acceleration = min_acceleration
    self.t_follow = t_follow
    self.v_cruise = v_cruise

  def publish(self, sm, pm):
    plan_send = messaging.new_message("frogpilotLongitudinalPlan")

    plan_send.valid = sm.all_checks(service_list=["carState", "controlsState"])

    frogpilotLongitudinalPlan = plan_send.frogpilotLongitudinalPlan
    frogpilotLongitudinalPlan.jerkFactor = float(self.jerk_factor)
    frogpilotLongitudinalPlan.maxAcceleration = float(self.max_acceleration)
    frogpilotLongitudinalPlan.minAcceleration = float(self.min_acceleration)
    frogpilotLongitudinalPlan.tFollow = float(self.t_follow)
    frogpilotLongitudinalPlan.vCruise = float(self.v_cruise)

    pm.send("frogpilotLongitudinalPlan", plan_send)
