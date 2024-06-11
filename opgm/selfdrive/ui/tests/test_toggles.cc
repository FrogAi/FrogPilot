#include "catch2/catch.hpp"

#include <QApplication>
#include <QTranslator>

#include "selfdrive/ui/qt/offroad/settings.h"

class SourceTranslator : public QTranslator {
public:
  bool isEmpty() const override {
    return false;
  }

  QString translate(const char *context, const char *source_text, const char *disambiguation = nullptr, int n = -1) const override {
    return source_text;
  }
};

TEST_CASE("TogglesPanel: alpha longitudinal description") {
  std::string fingerprint = GENERATE("CADILLAC_CT6_CC", "CADILLAC_XT5_CC", "CHEVROLET_BOLT_2017", "CHEVROLET_BOLT_2018", "CHEVROLET_BOLT_CC",
                                     "CHEVROLET_EQUINOX_CC", "CHEVROLET_MALIBU_CC", "CHEVROLET_SUBURBAN_CC", "CHEVROLET_TRAILBLAZER_CC", "CHEVROLET_VOLT_CC");

  capnp::MallocMessageBuilder msg;
  cereal::CarParams::Builder CP = msg.initRoot<cereal::CarParams>();
  CP.setCarFingerprint(fingerprint);
  CP.setExperimentalLongitudinalAvailable(true);
  kj::Array<capnp::word> words = capnp::messageToFlatArray(msg);

  kj::ArrayPtr<kj::byte> bytes = words.asBytes();

  Params().put("CarParamsPersistent", std::string(bytes.begin(), bytes.end()));

  // The runner's test translation replaces every string, and these are told apart by their English text
  SourceTranslator translator;
  QCoreApplication::installTranslator(&translator);

  TogglesPanel toggles(nullptr);
  QShowEvent event;

  toggles.showEvent(&event);

  QCoreApplication::removeTranslator(&translator);

  int opgm_descriptions = 0;
  for (ParamControl *toggle : toggles.findChildren<ParamControl *>()) {
    opgm_descriptions += toggle->getDescription().contains("openpilot cannot stop this car");
  }

  CAPTURE(fingerprint);
  REQUIRE(opgm_descriptions == 1);
}

TEST_CASE("TogglesPanel: Initial Max Speed with plain cruise") {
  auto [fingerprint, shown] = GENERATE(table<std::string, bool>({
    {"CHEVROLET_BOLT_CC", true},
    {"CHEVROLET_BOLT_EUV", false},
  }));

  capnp::MallocMessageBuilder msg;
  cereal::CarParams::Builder CP = msg.initRoot<cereal::CarParams>();
  CP.setCarFingerprint(fingerprint);
  CP.setOpenpilotLongitudinalControl(true);
  CP.setPcmCruise(true);
  kj::Array<capnp::word> words = capnp::messageToFlatArray(msg);

  kj::ArrayPtr<kj::byte> bytes = words.asBytes();

  Params().put("CarParamsPersistent", std::string(bytes.begin(), bytes.end()));

  TogglesPanel toggles(nullptr);
  QShowEvent event;

  toggles.showEvent(&event);

  CAPTURE(fingerprint);
  REQUIRE(toggles.findChild<InitialCruiseSpeedControl *>()->isHidden() != shown);
}
