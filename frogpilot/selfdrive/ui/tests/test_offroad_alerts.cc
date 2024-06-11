#include "catch2/catch.hpp"

#include <QApplication>
#include <QDir>
#include <QTemporaryDir>

#include "selfdrive/ui/qt/home.h"
#include "selfdrive/ui/qt/util.h"

#include "frogpilot/selfdrive/ui/tests/english_translator.h"

static void show_home(OffroadHome &home) {
  // The UI reads the alerts' list by a path from its own folder
  QString cwd = QDir::currentPath();
  QDir::setCurrent(QApplication::applicationDirPath() + "/..");

  home.show();

  QDir::setCurrent(cwd);
}

TEST_CASE("OffroadHome: top line") {
  auto [time_zone, width, shown] = GENERATE(table<const char *, int, bool>({
    {"America/New_York", 900, false},
    {"America/New_York", 2160, true},
    {"UTC", 2160, false},
  }));

  setenv("TZ", time_zone, 1);

  EnglishTranslator english_translator;

  OffroadHome home;
  home.setFixedSize(width, 1080);
  show_home(home);

  const QList<ElidedLabel *> labels = home.findChildren<ElidedLabel *>(QString(), Qt::FindDirectChildrenOnly);

  char today[64];
  const time_t now = time(nullptr);
  strftime(today, sizeof(today), "%A, %B %-d", localtime(&now));

  unsetenv("TZ");

  CAPTURE(time_zone, width);
  REQUIRE(labels.first()->isVisible() == shown);
  REQUIRE(labels.first()->text() == today);
  REQUIRE(labels.last()->text() == "FrogPilot v" + getVersion() + " - Crumbly Cheddar");
}

TEST_CASE("OffroadHome: use openpilot without the pedal") {
  bool notice = GENERATE(false, true);

  QTemporaryDir params_root;
  setenv("PARAMS_ROOT", qPrintable(params_root.path()), 1);

  Params params;
  params.put("Offroad_UpdateFailed", R"({"extra": "", "text": "other"})");
  params.put("PedalCar", "HONDA_CIVIC");
  if (notice) {
    params.put("Offroad_PedalMissing", R"({"extra": "", "text": "notice"})");
  }

  OffroadHome home;
  show_home(home);
  unsetenv("PARAMS_ROOT");

  OffroadAlert *alerts = home.findChild<OffroadAlert *>();
  // Every button reads the same in these tests, so this one goes by its place
  QPushButton *pedal_missing_btn = alerts->findChildren<QPushButton *>().last();

  REQUIRE(pedal_missing_btn->isVisible() == notice);

  if (notice) {
    pedal_missing_btn->click();

    REQUIRE_FALSE(alerts->isVisible());
    REQUIRE(params.get("Offroad_PedalMissing").empty());
    REQUIRE(params.get("PedalCar").empty());
  }
}
