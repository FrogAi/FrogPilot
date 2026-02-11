#define CATCH_CONFIG_RUNNER
#include "catch2/catch.hpp"

#include <QApplication>
#include <QDebug>
#include <QDir>
#include <QProcess>
#include <QTranslator>

int main(int argc, char **argv) {
  // unit tests for Qt
  QApplication app(argc, argv);

  // A bus of the tests' own, where test_network.cc can answer for NetworkManager
  QProcess bus;
  bus.start("dbus-daemon", {"--session", "--nofork", "--print-address"});
  if (bus.waitForReadyRead()) {
    qputenv("DBUS_SYSTEM_BUS_ADDRESS", bus.readLine().trimmed());
  }

  QString language_file = "main_test_en";
  qDebug() << "Loading language:" << language_file;

  QTranslator translator;
  QString translationsPath = QDir::cleanPath(qApp->applicationDirPath() + "/../translations");
  if (!translator.load(language_file, translationsPath)) {
    qDebug() << "Failed to load translation file!";
  }
  app.installTranslator(&translator);

  const int res = Catch::Session().run(argc, argv);

  bus.kill();
  bus.waitForFinished();

  return (res < 0xff ? res : 0xff);
}
