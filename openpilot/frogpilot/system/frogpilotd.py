import openpilot.cereal.messaging as messaging

from openpilot.common.realtime import Ratekeeper


class FrogPilotD:
  def __init__(self):
    self.sm = messaging.SubMaster(["deviceState"])

    self.rk = Ratekeeper(10)

  def run(self):
    while True:
      self.step()

      self.rk.keep_time()

  def step(self):
    self.sm.update(0)


def main():
  FrogPilotD().run()
