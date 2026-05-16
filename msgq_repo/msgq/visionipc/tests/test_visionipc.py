#!/usr/bin/env python3
import os
import time
import random
import unittest
import multiprocessing
import select
import socket
import numpy as np
from msgq.visionipc import VisionIpcServer, VisionIpcClient, VisionStreamType

def zmq_sleep(t=1):
  if "ZMQ" in os.environ:
    time.sleep(t)


def create_server(num_buffers):
  server = VisionIpcServer("camerad")
  server.create_buffers(VisionStreamType.VISION_STREAM_ROAD, num_buffers, False, 100, 100)
  server.start_listener()

  return server


def get_ipc_path():
  path = "/tmp/"
  if "OPENPILOT_PREFIX" in os.environ:
    path += os.environ["OPENPILOT_PREFIX"] + "_"

  return path + "visionipc_camerad"


def listen():
  if os.path.exists(get_ipc_path()):
    os.unlink(get_ipc_path())

  listener = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
  listener.bind(get_ipc_path())
  listener.listen()

  return listener


def request_buffers():
  client = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_ROAD, False)
  assert not client.connect(False)


def request_streams():
  assert VisionIpcClient.available_streams("camerad", False) == set()


def restart_with_more_buffers():
  server = create_server(1)
  client = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_ROAD, False)
  assert client.connect(True)

  buf = np.zeros(client.buffer_len, dtype=np.uint8)

  del server
  server = create_server(2)
  zmq_sleep()
  assert client.recv() is None

  for _ in range(2):
    server.send(VisionStreamType.VISION_STREAM_ROAD, buf)
    assert client.recv() is None
    assert not client.is_connected()

  assert client.connect(True)
  assert client.num_buffers == 2


def serve_after_empty_connection():
  server = create_server(1)

  with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
    while client.connect_ex(get_ipc_path()) != 0:
      time.sleep(0.01)

  assert VisionIpcClient.available_streams("camerad", True) == {VisionStreamType.VISION_STREAM_ROAD}
  del server


class TestVisionIpc(unittest.TestCase):

  def setup_vipc(self, name, *stream_types, num_buffers=1, rgb=False, width=100, height=100, conflate=False):
    self.server = VisionIpcServer(name)
    for stream_type in stream_types:
      self.server.create_buffers(stream_type, num_buffers, rgb, width, height)
    self.server.start_listener()

    if len(stream_types):
      self.client = VisionIpcClient(name, stream_types[0], conflate)
      self.assertTrue(self.client.connect(True))
    else:
      self.client = None

    zmq_sleep()
    return self.server, self.client

  def test_connect(self):
    self.setup_vipc("camerad", VisionStreamType.VISION_STREAM_ROAD)
    self.assertTrue(self.client.is_connected)

  def test_available_streams(self):
    for k in range(4):
      stream_types = set(random.choices([x.value for x in VisionStreamType], k=k))
      self.setup_vipc("camerad", *stream_types)
      available_streams = VisionIpcClient.available_streams("camerad", True)
      self.assertEqual(available_streams, stream_types)

  def test_buffers(self):
    width, height, num_buffers = 100, 200, 5
    self.setup_vipc("camerad", VisionStreamType.VISION_STREAM_ROAD, num_buffers=num_buffers, width=width, height=height)
    self.assertEqual(self.client.width, width)
    self.assertEqual(self.client.height, height)
    self.assertGreater(self.client.buffer_len, 0)
    self.assertEqual(self.client.num_buffers, num_buffers)

  def test_yuv_rgb(self):
    _, client_yuv = self.setup_vipc("camerad", VisionStreamType.VISION_STREAM_ROAD, rgb=False)
    _, client_rgb = self.setup_vipc("navd", VisionStreamType.VISION_STREAM_MAP, rgb=True)
    self.assertTrue(client_rgb.rgb)
    self.assertFalse(client_yuv.rgb)

  def test_send_single_buffer(self):
    self.setup_vipc("camerad", VisionStreamType.VISION_STREAM_ROAD)

    buf = np.zeros(self.client.buffer_len, dtype=np.uint8)
    buf.view('<i4')[0] = 1234
    self.server.send(VisionStreamType.VISION_STREAM_ROAD, buf, frame_id=1337)

    recv_buf = self.client.recv()
    self.assertIsNot(recv_buf, None)
    self.assertEqual(recv_buf.data.view('<i4')[0], 1234)
    self.assertEqual(self.client.frame_id, 1337)

  def test_no_conflate(self):
    self.setup_vipc("camerad", VisionStreamType.VISION_STREAM_ROAD)

    buf = np.zeros(self.client.buffer_len, dtype=np.uint8)
    self.server.send(VisionStreamType.VISION_STREAM_ROAD, buf, frame_id=1)
    self.server.send(VisionStreamType.VISION_STREAM_ROAD, buf, frame_id=2)

    recv_buf = self.client.recv()
    self.assertIsNot(recv_buf, None)
    self.assertEqual(self.client.frame_id, 1)

    recv_buf = self.client.recv()
    self.assertIsNot(recv_buf, None)
    self.assertEqual(self.client.frame_id, 2)

  def test_conflate(self):
    self.setup_vipc("camerad", VisionStreamType.VISION_STREAM_ROAD, conflate=True)

    buf = np.zeros(self.client.buffer_len, dtype=np.uint8)
    self.server.send(VisionStreamType.VISION_STREAM_ROAD, buf, frame_id=1)
    self.server.send(VisionStreamType.VISION_STREAM_ROAD, buf, frame_id=2)

    recv_buf = self.client.recv()
    self.assertIsNot(recv_buf, None)
    self.assertEqual(self.client.frame_id, 2)

    recv_buf = self.client.recv()
    self.assertIs(recv_buf, None)

  # the failures below are aborts, so the code under test runs in a process of its own
  def start_process(self, target, *args):
    process = multiprocessing.Process(target=target, args=args, daemon=True)
    process.start()

    return process

  def assert_exits_cleanly(self, process):
    process.join(10)
    self.assertEqual(process.exitcode, 0)

  def test_client_leaves_before_request(self):
    self.assert_exits_cleanly(self.start_process(serve_after_empty_connection))

  def test_server_closes_before_answer(self):
    for request in (request_buffers, request_streams):
      with self.subTest(request=request.__name__), listen() as listener:
        process = self.start_process(request)

        # closing a connection with its request unread resets it, as killing the server does
        connection, _ = listener.accept()
        select.select([connection], [], [], 10)
        connection.close()

        self.assert_exits_cleanly(process)

  def test_server_restarts_with_more_buffers(self):
    self.assert_exits_cleanly(self.start_process(restart_with_more_buffers))


if __name__ == "__main__":
  unittest.main()
