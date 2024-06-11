#include "selfdrive/ui/qt/offroad/settings.h"

#include <cassert>
#include <cmath>
#include <string>

#include <QDebug>
#include <QLabel>
#include <QRegularExpression>

#include "common/params.h"
#include "common/util.h"
#include "selfdrive/ui/ui.h"
#include "selfdrive/ui/qt/util.h"
#include "selfdrive/ui/qt/widgets/controls.h"
#include "selfdrive/ui/qt/widgets/input.h"
#include "system/hardware/hw.h"

#include "frogpilot/selfdrive/ui/qt/offroad/frogpilot_error_log.h"


void SoftwarePanel::checkForUpdates() {
  std::system("pkill -SIGUSR1 -f system.updated.updated");
}

SoftwarePanel::SoftwarePanel(QWidget* parent) : ListWidget(parent) {
  onroadLbl = new QLabel(tr("Updates are only downloaded while the car is off."));
  onroadLbl->setStyleSheet("font-size: 50px; font-weight: 400; text-align: left; padding-top: 30px; padding-bottom: 30px;");
  addItem(onroadLbl);

  // current version
  versionLbl = new LabelControl(tr("Current Version"), "");
  addItem(versionLbl);

  // FrogPilot variables
  const std::string branch = params.get("GitBranch");
  if (branch != "FrogPilot-Staging" && branch != "FrogPilot-Testing") {
    addItem(new ParamControl("AutomaticUpdates", FrogPilotPanel::tr(AUTOMATIC_UPDATES_TITLE), FrogPilotPanel::tr(AUTOMATIC_UPDATES_DESCRIPTION), ""));
  }

  addItem(new ParamControl("ShareFrogPilotData", FrogPilotPanel::tr(SHARE_DATA_TITLE), FrogPilotPanel::tr(SHARE_DATA_DESCRIPTION), ""));

  device_id_label = new LabelControl(FrogPilotPanel::tr(DEVICE_ID_TITLE), "", FrogPilotPanel::tr(DEVICE_ID_DESCRIPTION));
  addItem(device_id_label);

  // download update btn
  downloadBtn = new ButtonControl(tr("Download"), tr("CHECK"));
  connect(downloadBtn, &ButtonControl::clicked, [=]() {
    downloadBtn->setEnabled(false);
    if (downloadBtn->text() == tr("CHECK")) {
      checkForUpdates();
    } else {
      std::system("pkill -SIGHUP -f system.updated.updated");
    }
  });
  addItem(downloadBtn);

  // install update btn
  installBtn = new ButtonControl(tr("Install Update"), tr("INSTALL"));
  connect(installBtn, &ButtonControl::clicked, [=]() {
    installBtn->setEnabled(false);
    params.putBool("DoReboot", true);
  });
  addItem(installBtn);

  // branch selecting
  targetBranchBtn = new ButtonControl(tr("Target Branch"), tr("SELECT"));
  connect(targetBranchBtn, &ButtonControl::clicked, [=]() {
    if (params.get("UpdaterAvailableBranches").empty()) {
      ConfirmationDialog::alert(tr("Failed to get available branches. Ensure you're connected to the internet and try again."), this);
      return;
    }

    auto current = params.get("GitBranch");
    QStringList branches = QString::fromStdString(params.get("UpdaterAvailableBranches")).split(",");

    // FrogPilot variables
    if (params.getBool("IsTestedBranch")) {
      branches = branches.filter(QRegularExpression("^FrogPilot(?!-Development|-Vetting)"));
    }

    for (QString b : {current.c_str(), "devel-staging", "devel", "nightly", "master-ci", "master"}) {
      auto i = branches.indexOf(b);
      if (i >= 0) {
        branches.removeAt(i);
        branches.insert(0, b);
      }
    }

    QString cur = QString::fromStdString(params.get("UpdaterTargetBranch"));
    QString selection = MultiOptionDialog::getSelection(tr("Select a branch"), branches, cur, this);
    if (!selection.isEmpty()) {
      params.put("UpdaterTargetBranch", selection.toStdString());
      targetBranchBtn->setValue(QString::fromStdString(params.get("UpdaterTargetBranch")));
      checkForUpdates();
    }
  });
  addItem(targetBranchBtn);

  // uninstall button
  auto uninstallBtn = new ButtonControl(tr("Uninstall %1").arg(getBrand()), tr("UNINSTALL"));
  connect(uninstallBtn, &ButtonControl::clicked, [&]() {
    if (!uiState()->engaged()) {
      if (ConfirmationDialog::confirm(tr("Are you sure you want to uninstall?"), tr("Uninstall"), this)) {
        // Check engaged again in case it changed while the dialog was open
        if (!uiState()->engaged()) {
          // FrogPilot variables
          const bool keep_settings = ConfirmationDialog(FrogPilotPanel::tr("Keep your FrogPilot settings and stats for the next time you install FrogPilot? "
                                                                           "Choose \"Erase\" if someone else will use this device."),
                                                        FrogPilotPanel::tr("Keep"), FrogPilotPanel::tr("Erase"), true, this).exec();

          // The question also closes when the settings do, which isn't an answer
          if (!isVisible() || uiState()->engaged()) {
            return;
          }

          params.putBool("EraseSettingsCopy", !keep_settings);

          params.putBool("DoUninstall", true);
        }
      }
    } else {
      ConfirmationDialog::alert(tr("Disengage to Uninstall"), this);
    }
  });
  addItem(uninstallBtn);

  // FrogPilot variables
  ButtonControl *error_log_button = new ButtonControl(FrogPilotPanel::tr(ERROR_LOG_TITLE), FrogPilotPanel::tr(ERROR_LOG_BUTTON),
                                                      FrogPilotPanel::tr(ERROR_LOG_DESCRIPTION));
  QObject::connect(error_log_button, &ButtonControl::clicked, this, [this]() {
    show_error_log(this);
  });
  addItem(error_log_button);

  fs_watch = new ParamWatcher(this);
  QObject::connect(fs_watch, &ParamWatcher::paramChanged, [=](const QString &param_name, const QString &param_value) {
    updateLabels();
  });

  connect(uiState(), &UIState::offroadTransition, [=](bool offroad) {
    is_onroad = !offroad;
    updateLabels();
  });

  updateLabels();
}

void SoftwarePanel::showEvent(QShowEvent *event) {
  // nice for testing on PC
  installBtn->setEnabled(true);

  updateLabels();

  // FrogPilot variables
  QString device_id = QString::fromStdString(params.get("FrogPilotDongleId"));
  device_id.replace(QRegularExpression("(.{4})(?!$)"), "\\1 ");

  device_id_label->setText(device_id);
  device_id_label->setVisible(!device_id.isEmpty());
}

void SoftwarePanel::updateLabels() {
  // add these back in case the files got removed
  fs_watch->addParam("LastUpdateTime");
  fs_watch->addParam("UpdateFailedCount");
  fs_watch->addParam("UpdaterState");
  fs_watch->addParam("UpdateAvailable");

  if (!isVisible()) {
    return;
  }

  // updater only runs offroad
  onroadLbl->setVisible(is_onroad);
  downloadBtn->setVisible(!is_onroad);

  // download update
  QString updater_state = QString::fromStdString(params.get("UpdaterState"));
  bool failed = std::atoi(params.get("UpdateFailedCount").c_str()) > 0;
  if (updater_state != "idle") {
    downloadBtn->setEnabled(false);
    downloadBtn->setValue(updater_state);
  } else {
    if (failed) {
      downloadBtn->setText(tr("CHECK"));
      downloadBtn->setValue(tr("failed to check for update"));
    } else if (params.getBool("UpdaterFetchAvailable")) {
      downloadBtn->setText(tr("DOWNLOAD"));
      downloadBtn->setValue(tr("update available"));
    } else {
      QString lastUpdate = tr("never");
      auto tm = params.get("LastUpdateTime");
      if (!tm.empty()) {
        lastUpdate = timeAgo(QDateTime::fromString(QString::fromStdString(tm + "Z"), Qt::ISODate));
      }
      downloadBtn->setText(tr("CHECK"));
      downloadBtn->setValue(tr("up to date, last checked %1").arg(lastUpdate));
    }
    downloadBtn->setEnabled(true);
  }
  targetBranchBtn->setValue(QString::fromStdString(params.get("UpdaterTargetBranch")));

  // current + new versions
  versionLbl->setText(QString::fromStdString(params.get("UpdaterCurrentDescription")));
  versionLbl->setDescription(QString::fromStdString(params.get("UpdaterCurrentReleaseNotes")));

  installBtn->setVisible(!is_onroad && params.getBool("UpdateAvailable"));
  installBtn->setValue(QString::fromStdString(params.get("UpdaterNewDescription")));
  installBtn->setDescription(QString::fromStdString(params.get("UpdaterNewReleaseNotes")));

  update();
}
