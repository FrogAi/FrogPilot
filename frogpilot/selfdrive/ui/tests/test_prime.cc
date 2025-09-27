#include "catch2/catch.hpp"

#include <QApplication>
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
