#include "catch2/catch.hpp"

#include <QFile>
#include <QHBoxLayout>
#include <QStandardPaths>
#include <QTemporaryDir>

#include "frogpilot/selfdrive/ui/qt/widgets/frogpilot_restore_button.h"

// Python as it is, apart from the two functions that read and change the device
struct Python {
  Python(const QString &available, const QString &restore_error) {
    QFile python(temp.filePath("python3"));
    python.open(QIODevice::WriteOnly);
    python.write(QString(R"(#!/bin/sh
exec %1 -c "from unittest import mock
from openpilot.frogpilot.system.updated import frogpilot_restore
mock.patch.object(frogpilot_restore, 'is_available', return_value=%2).start()
mock.patch.object(frogpilot_restore, 'restore', side_effect=%3).start()
$2"
)").arg(QStandardPaths::findExecutable("python3"), available, restore_error).toUtf8());
    python.setPermissions(QFile::ExeOwner | QFile::ReadOwner);

    qputenv("PATH", temp.path().toUtf8() + ":" + path);
  }

  ~Python() {
    qputenv("PATH", path);
  }

  QByteArray path = qgetenv("PATH");

  QTemporaryDir temp;
};

TEST_CASE("FrogPilotRestoreButton: reboots once, after a restore that worked") {
  QString restore_error = GENERATE(QString("None"), QString("OSError"));
  Python python("True", restore_error);

  int reboots = 0;

  QPushButton reboot_btn;
  QObject::connect(&reboot_btn, &QPushButton::clicked, [&reboots]() {
    reboots++;
  });

  FrogPilotRestoreButton restore_btn(&reboot_btn);
  restore_btn.click();
  restore_btn.click();

  REQUIRE(reboots == int(restore_error == "None"));
}

TEST_CASE("FrogPilotRestoreButton: shown with a version to restore") {
  QString available = GENERATE(QString("False"), QString("True"));
  Python python(available, "None");

  QPushButton reboot_btn;
  QWidget page;

  FrogPilotRestoreButton *restore_btn = new FrogPilotRestoreButton(&reboot_btn);
  QHBoxLayout *layout = new QHBoxLayout(&page);

  layout->addWidget(restore_btn);
  page.show();

  REQUIRE(restore_btn->isVisible() == (available == "True"));
}
