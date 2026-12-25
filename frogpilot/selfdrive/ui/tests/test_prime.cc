#include "catch2/catch.hpp"

#include <QApplication>
#include <QDir>
#include <QNetworkProxy>

#include "selfdrive/ui/qt/offroad/settings.h"
#include "selfdrive/ui/qt/request_repeater.h"
#include "selfdrive/ui/qt/widgets/prime.h"

struct Unpaired {
  Unpaired() {
    // Requests stop at a port nothing listens on, so none reaches comma's server
    QNetworkProxy::setApplicationProxy(QNetworkProxy(QNetworkProxy::HttpProxy, "127.0.0.1", 9));

    params.put("DongleId", "0000000000000000");

    reset();

    s->setPrimeType(PrimeType::UNPAIRED);
  }

  ~Unpaired() {
    params.remove("DongleId");

    reset();
  }

  // Stock's windows connect to these without a context object, so the windows earlier cases destroyed stay connected
  void reset() {
    QObject::disconnect(device(), &Device::interactiveTimeout, nullptr, nullptr);
    QObject::disconnect(s, &UIState::offroadTransition, nullptr, nullptr);
    QObject::disconnect(s, &UIState::primeChanged, nullptr, nullptr);
    QObject::disconnect(s, &UIState::primeTypeChanged, nullptr, nullptr);

    device()->resetInteractiveTimeout();
    QMetaObject::invokeMethod(s, "update");
  }

  Params params;

  UIState *s = uiState();
};

// A request's other timer runs once
bool asks(RequestRepeater *repeater) {
  for (QTimer *timer : repeater->findChildren<QTimer *>()) {
    if (!timer->isSingleShot()) {
      QTimerEvent timeout(timer->timerId());
      QCoreApplication::sendEvent(timer, &timeout);
    }
  }

  return repeater->active();
}

TEST_CASE("PairingPopup: closes once paired") {
  Unpaired unpaired;
  QWidget page;
  PairingPopup popup(&page);
  popup.show();
  bool shown = popup.isVisible();

  unpaired.s->setPrimeType(PrimeType::NONE);

  REQUIRE(shown);
  REQUIRE_FALSE(popup.isVisible());
}

TEST_CASE("PairingPopup: screen stays on") {
  bool ignition = GENERATE(false, true);
  Unpaired unpaired;
  QWidget page;
  PairingPopup popup(&page);
  popup.show();
  unpaired.s->scene.ignition = ignition;

  bool timed_out = false;
  QObject::connect(device(), &Device::interactiveTimeout, &page, [&timed_out]() {
    timed_out = true;
  });

  int frames = 0;
  while (!timed_out && frames < 6 * 60 * UI_FREQ) {
    emit unpaired.s->uiUpdate(*unpaired.s);
    frames++;
  }

  unpaired.s->scene.ignition = false;

  REQUIRE(frames >= 5 * 60 * UI_FREQ);
  REQUIRE(timed_out == ignition);
}

TEST_CASE("SetupWidget: pairing checked onroad") {
  Unpaired unpaired;
  SetupWidget setup;
  RequestRepeater *repeater = static_cast<RequestRepeater *>(setup.findChild<HttpRequest *>());
  DevicePanel panel(nullptr);
  unpaired.s->scene.started = true;

  bool asked_before = asks(repeater);
  panel.show();

  REQUIRE_FALSE(asked_before);
  REQUIRE(asks(repeater));
}

TEST_CASE("SetupWidget: uploads ignored") {
  Unpaired unpaired;
  SetupWidget setup;
  QString cwd = QDir::currentPath();
  QDir::setCurrent(QCoreApplication::applicationDirPath() + "/..");

  QMetaObject::invokeMethod(&setup, "replyFinished", Q_ARG(QString, "{\"ignore_uploads\": true}"), Q_ARG(bool, true));
  std::string notice = unpaired.params.get("Offroad_UploadsIgnored");
  QMetaObject::invokeMethod(&setup, "replyFinished", Q_ARG(QString, "{\"ignore_uploads\": false}"), Q_ARG(bool, true));

  QDir::setCurrent(cwd);

  REQUIRE(notice.find("Uploads ignored") != std::string::npos);
  REQUIRE(unpaired.params.get("Offroad_UploadsIgnored").empty());
}
