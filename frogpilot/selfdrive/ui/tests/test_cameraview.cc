#include "catch2/catch.hpp"

#include "msgq/msgq.h"
#include "msgq/visionipc/visionipc_server.h"
#include "selfdrive/ui/qt/widgets/cameraview.h"

// Takes frames without a screen to draw them on
class Camera : public CameraWidget {
public:
  Camera() : CameraWidget("camerad", VISION_STREAM_ROAD, false) {
    QObject::disconnect(this, &CameraWidget::vipcThreadConnected, nullptr, nullptr);
    showEvent(nullptr);
  }

  bool has_frame() {
    std::lock_guard lk(frame_lock);
    return !frames.empty();
  }
};

struct Cameras {
  Cameras() {
    server.create_buffers(VISION_STREAM_ROAD, YUV_BUFFER_COUNT, false, 64, 64);
    server.create_buffers(VISION_STREAM_WIDE_ROAD, YUV_BUFFER_COUNT, false, 64, 64);
    server.start_listener();
  }

  void send(VisionStreamType type) {
    VisionIpcBufExtra extra = {};
    server.send(server.get_buffer(type), &extra);

    QThread::msleep(5);
  }

  int readers(VisionStreamType type) {
    msgq_queue_t queue;
    msgq_new_queue(&queue, get_endpoint_name("camerad", type).c_str(), DEFAULT_SEGMENT_SIZE);
    int count = *queue.num_readers;
    msgq_close_queue(&queue);

    return count;
  }

  VisionIpcServer server{"camerad"};
};

TEST_CASE("CameraWidget: switch cameras") {
  Cameras cameras;
  Camera camera;

  VisionStreamType old_type = VISION_STREAM_ROAD;
  while (!camera.has_frame()) {
    cameras.send(old_type);
  }

  for (VisionStreamType type : {VISION_STREAM_WIDE_ROAD, VISION_STREAM_ROAD}) {
    cameras.send(type);

    camera.setStreamType(type);
    while (camera.getStreamType() != type) {
      cameras.send(old_type);
    }

    // Long enough to connect and take a frame that waited
    QThread::msleep(50);
    REQUIRE_FALSE(camera.has_frame());

    while (!camera.has_frame()) {
      cameras.send(type);
    }

    old_type = type;
  }

  REQUIRE(cameras.readers(VISION_STREAM_ROAD) == 1);
  REQUIRE(cameras.readers(VISION_STREAM_WIDE_ROAD) == 1);
}
