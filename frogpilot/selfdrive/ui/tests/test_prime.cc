#include "catch2/catch.hpp"

#include <QApplication>
#include <QDir>
#include <QNetworkProxy>

#include "common/params.h"
#include "selfdrive/ui/qt/widgets/prime.h"
#include "selfdrive/ui/ui.h"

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
