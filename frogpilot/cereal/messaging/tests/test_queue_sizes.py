import cereal.messaging as messaging


class TestQueueSizes:
  def test_long_nav_route(self):
    coordinates = [{"latitude": 40., "longitude": -100.}] * 200000

    msg = messaging.new_message("navRoute", valid=True)
    msg.navRoute.coordinates = coordinates

    pm = messaging.PubMaster(["navRoute"])
    sm = messaging.SubMaster(["navRoute"])

    pm.send("navRoute", msg)
    sm.update(1000)

    assert len(sm["navRoute"].coordinates) == len(coordinates)
