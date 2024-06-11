#include "catch2/catch.hpp"

#include <QApplication>
#include <QDir>
#include <QTemporaryDir>

#include "selfdrive/ui/qt/home.h"

static void show_home(OffroadHome &home) {
  // The UI reads the alerts' list by a path from its own folder
  QString cwd = QDir::currentPath();
  QDir::setCurrent(QApplication::applicationDirPath() + "/..");

  home.show();

  QDir::setCurrent(cwd);
}

TEST_CASE("OffroadHome: close the pedal notice") {
  // The notice can also go away in the same refresh that brings the next alert
  bool notice_stays = GENERATE(true, false);

  QTemporaryDir params_root;
  setenv("PARAMS_ROOT", qPrintable(params_root.path()), 1);

  Params params;
  params.put("Offroad_PedalLong", R"({"extra": "", "text": "notice"})");

  OffroadHome home;
  show_home(home);
  unsetenv("PARAMS_ROOT");

  OffroadAlert *alerts = home.findChild<OffroadAlert *>();
  REQUIRE(alerts->isVisible());

  alerts->findChildren<QPushButton *>().first()->click();

  REQUIRE(!alerts->isVisible());
  REQUIRE(!params.get("Offroad_PedalLong").empty());
  REQUIRE(!params.getBool("PedalLongNoticeDismissed"));

  if (!notice_stays) {
    params.remove("Offroad_PedalLong");
  }
  params.put("Offroad_UpdateFailed", R"({"extra": "", "text": "other"})");
  home.hide();
  show_home(home);

  CAPTURE(notice_stays);
  REQUIRE(alerts->isVisible());
}

TEST_CASE("OffroadHome: dismiss the pedal notice") {
  bool notice = GENERATE(false, true);
  bool snooze = GENERATE(false, true);

  QTemporaryDir params_root;
  setenv("PARAMS_ROOT", qPrintable(params_root.path()), 1);

  Params params;
  params.put(snooze ? "Offroad_ConnectivityNeeded" : "Offroad_UpdateFailed", R"({"extra": "", "text": "other"})");
  if (notice) {
    params.put("Offroad_PedalLong", R"({"extra": "", "text": "notice"})");
  }

  OffroadHome home;
  show_home(home);
  unsetenv("PARAMS_ROOT");

  OffroadAlert *alerts = home.findChild<OffroadAlert *>();
  // Every button reads the same in these tests, so this one goes by its place
  QPushButton *pedal_long_btn = alerts->findChildren<QPushButton *>().at(2);

  CAPTURE(notice, snooze);
  REQUIRE(alerts->isVisible());
  REQUIRE(pedal_long_btn->isVisible() == (notice && !snooze));

  if (notice && !snooze) {
    pedal_long_btn->click();

    REQUIRE(!alerts->isVisible());
    REQUIRE(home.findChildren<QPushButton *>(QString(), Qt::FindDirectChildrenOnly).last()->text().startsWith("1"));
    REQUIRE(params.get("Offroad_PedalLong").empty());
    REQUIRE(params.getBool("PedalLongNoticeDismissed"));

    params.put("Offroad_Recalibration", R"({"extra": "", "text": "another"})");
    home.hide();
    show_home(home);

    REQUIRE(alerts->isVisible());
  }
}
