#include "catch2/catch.hpp"

#include "selfdrive/ui/qt/offroad/settings.h"

#include "frogpilot/selfdrive/ui/tests/english_translator.h"

TEST_CASE("TogglesPanel: Driving Personality") {
  Params params;
  params.put("LongitudinalPersonality", "2");

  TogglesPanel toggles(nullptr);
  QButtonGroup *personalities = toggles.findChild<ButtonParamControl *>()->findChild<QButtonGroup *>();

  int shown = personalities->checkedId();

  personalities->button(0)->click();

  REQUIRE(shown == 2);
  REQUIRE(params.get("LongitudinalPersonality") == "0");
}

TEST_CASE("TogglesPanel: Experimental Mode unavailable") {
  auto [holds_one_speed, reason] = GENERATE(table<bool, QString>({
    {false, "Experimental mode is currently unavailable on this car since the car's stock ACC"},
    {true, "Experimental Mode is not available because openpilot cannot control this car's speed."},
  }));

  EnglishTranslator english_translator;

  MessageBuilder msg;
  msg.initRoot<cereal::CarParams>();

  kj::ArrayPtr<capnp::byte> bytes = msg.toBytes();
  Params().put("CarParamsPersistent", std::string(bytes.begin(), bytes.end()));

  uiState()->frogpilot_toggles["holds_one_speed"] = holds_one_speed;

  TogglesPanel toggles(nullptr);
  QShowEvent event;

  toggles.showEvent(&event);

  int descriptions = 0;
  for (ParamControl *toggle : toggles.findChildren<ParamControl *>()) {
    descriptions += toggle->getDescription().startsWith("<b>" + reason);
  }

  CAPTURE(holds_one_speed);
  REQUIRE(descriptions == 1);
}

TEST_CASE("TogglesPanel: Initial Max Speed") {
  const bool openpilot_long = GENERATE(false, true);

  MessageBuilder msg;
  msg.initRoot<cereal::CarParams>().setOpenpilotLongitudinalControl(openpilot_long);

  kj::ArrayPtr<capnp::byte> bytes = msg.toBytes();
  Params().put("CarParamsPersistent", std::string(bytes.begin(), bytes.end()));

  TogglesPanel toggles(nullptr);
  QShowEvent event;

  toggles.showEvent(&event);

  CAPTURE(openpilot_long);
  REQUIRE(toggles.findChild<InitialCruiseSpeedControl *>()->isHidden() != openpilot_long);
}

TEST_CASE("InitialCruiseSpeedControl: steps") {
  auto [is_metric, saved, shown, raised, lowered] = GENERATE(table<bool, std::string, QString, std::string, std::string>({
    {false, "40", "25", "48", "40"},
    {false, "145", "90", "145", "137"},
    {true, "72", "72", "75", "70"},
  }));

  Params params;
  params.putBool("IsMetric", is_metric);

  CAPTURE(is_metric, saved);
  for (auto [button, expected] : {std::pair(1, lowered), std::pair(2, raised)}) {
    params.put("InitialCruiseSpeedKph", saved);

    InitialCruiseSpeedControl control("", "", "");
    REQUIRE(control.findChildren<QLabel *>().last()->text().startsWith(shown));

    control.findChildren<QPushButton *>()[button]->click();
    REQUIRE(params.get("InitialCruiseSpeedKph") == expected);
  }
}
