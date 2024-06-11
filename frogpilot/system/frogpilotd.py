import cereal.messaging as messaging

from openpilot.common.realtime import Ratekeeper


class FrogPilotD:
  def __init__(self):
    self.rk = Ratekeeper(10)

    self.sm = messaging.SubMaster(["deviceState"])

  def run(self):
    while True:
      self.step()

      self.rk.keep_time()

  def step(self):
    self.sm.update(0)


def main():
  FrogPilotD().run()
