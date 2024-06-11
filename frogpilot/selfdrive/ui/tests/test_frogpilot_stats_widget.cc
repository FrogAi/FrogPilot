#include "catch2/catch.hpp"

#include <QNetworkProxy>

#include "selfdrive/ui/ui.h"

#include "frogpilot/selfdrive/ui/qt/widgets/frogpilot_stats_widget.h"
#include "frogpilot/selfdrive/ui/tests/english_translator.h"

const QString ANSWER = R"({
  "all": {"distance": 23940.2, "minutes": 46440, "routes": 1871},
  "week": {"distance": 241.0, "minutes": 510, "routes": 19}
})";

static bool clock_set = true;

// Stands in for the C library's, so a case can run before the device knows the time
time_t time(time_t *seconds) noexcept {
  time_t now = 0;
  if (clock_set) {
    now = std::chrono::system_clock::to_time_t(std::chrono::system_clock::now());
  }

  if (seconds != nullptr) {
    *seconds = now;
  }

  return now;
}

struct StatsBox {
  explicit StatsBox(bool shown = true) {
    // Requests stop at a port nothing listens on, so none reaches comma's server
    QNetworkProxy::setApplicationProxy(QNetworkProxy(QNetworkProxy::HttpProxy, "127.0.0.1", 9));

    params.put("DongleId", "0123456789abcdef");
    params.put("FrogPilotStats", R"({"FrogPilotDrives": 412})");

    widget = new FrogPilotStatsWidget;
    widget->refresh();
    widget->setVisible(shown);

    request = widget->findChild<HttpRequest *>();
  }

  ~StatsBox() {
    delete widget;

    for (const char *key : {"ApiCache_DriveStats", "DongleId", "FrogPilotStats", "IsMetric"}) {
      params.remove(key);
    }
  }

  void answer() {
    emit request->requestDone(ANSWER, true, QNetworkReply::NoError);
  }

  // The path the home screen's next refresh asks for, if it asks. Nothing answers, so the request fails
  QString asked() {
    uiState()->sm->update(0);
    widget->refresh();

    QString path;
    if (request->active()) {
      path = qApp->findChildren<QNetworkReply *>().last()->url().path();
    }

    while (request->active()) {
      QCoreApplication::processEvents();
    }

    return path;
  }

  QStringList texts() {
    QStringList texts;
    for (QLabel *label : widget->findChildren<QLabel *>()) {
      if (label->isVisible()) {
        texts << label->text();
      }
    }

    return texts;
  }

  Params params;

  FrogPilotStatsWidget *widget;
  HttpRequest *request;
};

TEST_CASE("FrogPilotStatsWidget: fetch when viewed") {
  const QString path = "/v1.1/devices/0123456789abcdef/stats";

  // A comma prime member's home screen never shows the box, but the settings page still reads the numbers
  StatsBox box(false);
  PubMaster pm({"deviceState"});

  auto set_network = [&](cereal::DeviceState::NetworkType network_type) {
    MessageBuilder msg;
    msg.initEvent().initDeviceState().setNetworkType(network_type);
    pm.send("deviceState", msg);
  };

  auto set_screen_timeout = [](int seconds) {
    device()->resetInteractiveTimeout(seconds);
    emit uiState()->uiUpdate(*uiState());
  };

  // A new publisher drops the readers an earlier test left, and they only come back when they next read
  REQUIRE(box.asked().isEmpty());

  set_network(cereal::DeviceState::NetworkType::WIFI);

  clock_set = false;
  const QString asked_without_clock = box.asked();
  clock_set = true;

  REQUIRE(asked_without_clock.isEmpty());
  REQUIRE(box.asked() == path);
  REQUIRE(box.asked() == path);

  set_screen_timeout(0);

  REQUIRE(box.asked().isEmpty());

  box.answer();
  set_screen_timeout(30);

  REQUIRE(box.asked().isEmpty());

  box.widget->show();

  REQUIRE(box.asked() == path);

  box.answer();

  REQUIRE(box.asked().isEmpty());

  set_screen_timeout(0);
  set_screen_timeout(30);

  REQUIRE(box.asked() == path);

  set_network(cereal::DeviceState::NetworkType::NONE);
  uiState()->sm->update(0);
}

TEST_CASE("FrogPilotStatsWidget: openpilot stats") {
  EnglishTranslator english_translator;
  StatsBox box;

  REQUIRE(box.texts().contains("--"));

  box.answer();

  REQUIRE(box.texts() == QStringList({"ALL TIME", "1,871", "Drives", "23,940", "Miles", "774", "Hours", "PAST WEEK", "19", "Drives", "241", "Miles", "8",
                                      "Hours", "FROGPILOT", "412", "Drives", "0", "Miles", "0", "Hours"}));

  box.params.putBool("IsMetric", true);
  emit box.request->requestDone("", false, QNetworkReply::ConnectionRefusedError);
  box.widget->refresh();

  REQUIRE(box.texts() == QStringList({"ALL TIME", "1,871", "Drives", "38,528", "KM", "774", "Hours", "PAST WEEK", "19", "Drives", "388", "KM", "8",
                                      "Hours", "FROGPILOT", "412", "Drives", "0", "KM", "0", "Hours"}));

  SwappedMarksTranslator swapped_marks_translator;
  box.widget->refresh();

  REQUIRE(box.texts().contains("38.528"));
  REQUIRE(StatsBox().texts() == box.texts());
}
