#include "frogpilot/selfdrive/ui/qt/widgets/frogpilot_restore_button.h"

#include <QProcess>

static bool run_python(const QString &statement) {
  return QProcess::execute("python3", {"-c", "from openpilot.frogpilot.system.updated import frogpilot_restore; " + statement}) == 0;
}

FrogPilotRestoreButton::FrogPilotRestoreButton(QPushButton *reboot_btn) : QPushButton("Restore") {
  if (!run_python("exit(not frogpilot_restore.is_available())")) {
    hide();
  }

  QObject::connect(this, &QPushButton::clicked, [=]() {
    if (run_python("frogpilot_restore.restore()")) {
      // Another tap would bring the new version back
      setEnabled(false);

      reboot_btn->click();
    }
  });
}
