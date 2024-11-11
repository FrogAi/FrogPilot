#include "catch2/catch.hpp"

#include "selfdrive/ui/ui.h"

FirstOrderFilter Device::*brightness_member();

// An explicit instantiation may name a private member, which lets the test read the brightness the screen is set to
template <FirstOrderFilter Device::*member>
struct BrightnessAccess {
  friend FirstOrderFilter Device::*brightness_member() {
    return member;
  }
};

template struct BrightnessAccess<&Device::brightness_filter>;

float settled_brightness(float light_sensor) {
  UIState *s = uiState();
  UIScene scene = s->scene;

  s->scene.light_sensor = light_sensor;
  s->scene.started = true;

  Device screen;
  for (int i = 0; i < 60 * UI_FREQ; i++) {
    screen.update(*s);
  }

  s->scene = scene;

  return std::nearbyint((screen.*brightness_member()).x());
}

TEST_CASE("Device: brightness") {
  REQUIRE(settled_brightness(-1) == BACKLIGHT_OFFROAD);
  REQUIRE(settled_brightness(0) == 10);
  REQUIRE(settled_brightness(100) == 100);
}
