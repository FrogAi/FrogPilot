#include "catch2/catch.hpp"

#include "selfdrive/ui/qt/network/networking.h"

TEST_CASE("AdvancedNetworking: metered Wi-Fi") {
  WifiManager wifi(nullptr);
  AdvancedNetworking page(nullptr, &wifi);
  MultiButtonControl *metered = page.findChild<MultiButtonControl *>();
  QButtonGroup *choices = metered->findChild<QButtonGroup *>();

  wifi.ipv4_address = "192.168.1.2";
  page.refresh();
  bool connected = choices->button(1)->isEnabled();

  metered->setCheckedButton(1);
  wifi.ipv4_address = "";
  page.refresh();

  REQUIRE(connected);
  REQUIRE_FALSE(choices->button(1)->isEnabled());
  REQUIRE(choices->checkedId() == 0);
}
