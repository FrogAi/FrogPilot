#include "catch2/catch.hpp"

#include <zmq.h>

#include "selfdrive/ui/qt/util.h"
#include "system/hardware/hw.h"

// Takes the software logs in logmessaged's place
struct SoftwareLogs {
  SoftwareLogs() {
    int timeout = 5000;
    zmq_setsockopt(socket, ZMQ_RCVTIMEO, &timeout, sizeof(timeout));

    REQUIRE(zmq_bind(socket, Path::swaglog_ipc().c_str()) == 0);
  }

  ~SoftwareLogs() {
    zmq_close(socket);
    zmq_ctx_destroy(context);
  }

  QString read() {
    zmq_msg_t msg;
    zmq_msg_init(&msg);

    REQUIRE(zmq_msg_recv(&msg, socket, 0) != -1);
    QString line = QString::fromUtf8(static_cast<char *>(zmq_msg_data(&msg)), zmq_msg_size(&msg));

    zmq_msg_close(&msg);

    return line;
  }

  void *context = zmq_ctx_new();
  void *socket = zmq_socket(context, ZMQ_PULL);
};

TEST_CASE("swagLogMessageHandler: uploads paused") {
  Params params;
  SoftwareLogs logs;

  const std::vector<std::tuple<bool, bool, bool>> cases = {{false, false, true}, {true, false, false}, {true, true, true}};
  for (const auto &[no_uploads, only_while_driving, logged] : cases) {
    params.putBool("DisableOnroadUploads", only_while_driving);
    params.putBool("NoUploads", no_uploads);

    // The map library's own words
    swagLogMessageHandler(QtWarningMsg, {}, "[ ERROR ]  \"{unknown}[Style]: Failed to load tile 15/16592/11272=>15 for source roads: Connection refused\"");
    swagLogMessageHandler(QtWarningMsg, {}, "next line");

    QString lines;
    while (!lines.contains("next line")) {
      lines += logs.read();
    }

    CAPTURE(no_uploads, only_while_driving);
    REQUIRE(lines.contains("16592") == logged);
  }
}
