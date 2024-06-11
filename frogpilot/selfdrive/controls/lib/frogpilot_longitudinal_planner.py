class FrogPilotLongitudinalPlanner:
  def update(self, jerk_factor, max_acceleration, min_acceleration, sm, t_follow, v_cruise, frogpilot_toggles):
    self.jerk_factor = jerk_factor
    self.max_acceleration = max_acceleration
    self.min_acceleration = min_acceleration
    self.t_follow = t_follow
    self.v_cruise = v_cruise
