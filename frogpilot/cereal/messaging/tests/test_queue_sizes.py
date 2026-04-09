import cereal.messaging as messaging


class TestQueueSizes:
  def test_largest_log_message(self):
    # logmessaged publishes records of up to 2 MB
    record = "a" * (2 * 1024 * 1024)

    for service in ("errorLogMessage", "logMessage"):
      pub_sock = messaging.pub_sock(service)
      sub_sock = messaging.sub_sock(service, timeout=1000)

      pub_sock.send(messaging.new_message(None, valid=True, **{service: record}).to_bytes())

      assert getattr(messaging.recv_one(sub_sock), service) == record

  def test_long_nav_route(self):
    coordinates = [{"latitude": 40., "longitude": -100.}] * 200000

    msg = messaging.new_message("navRoute", valid=True)
    msg.navRoute.coordinates = coordinates

    pm = messaging.PubMaster(["navRoute"])
    sm = messaging.SubMaster(["navRoute"])

    pm.send("navRoute", msg)
    sm.update(1000)

    assert len(sm["navRoute"].coordinates) == len(coordinates)
