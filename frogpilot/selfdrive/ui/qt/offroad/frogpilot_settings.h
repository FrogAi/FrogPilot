#pragma once

#include <QScrollArea>
#include <QScrollBar>
#include <QScroller>

#include "frogpilot/selfdrive/ui/frogpilot_ui.h"
#include "frogpilot/selfdrive/ui/qt/widgets/frogpilot_controls.h"

const char *const AUTOMATIC_UPDATES_DESCRIPTION = QT_TRANSLATE_NOOP(
  "FrogPilotPanel",
  "<b>Download and install new versions of FrogPilot automatically while your car is off.</b> "
  "Your device downloads them over Wi-Fi. "
  "A phone's hotspot counts as Wi-Fi and uses your phone's data unless it is marked as metered, which makes your device wait for other Wi-Fi. "
  "Android phones usually mark their own hotspot as metered. "
  "You can mark any hotspot as metered or unmetered yourself in your device's network settings. "
  "After three days without Wi-Fi, your device uses any connection it has, even a SIM card or a metered hotspot. "
  "It restarts to install them after its screen turns off. "
  "When this is off, updates wait until you download them on this page."
);
const char *const AUTOMATIC_UPDATES_TITLE = QT_TRANSLATE_NOOP("FrogPilotPanel", "Automatically Update FrogPilot");

const char *const DEVICE_ID_DESCRIPTION = QT_TRANSLATE_NOOP(
  "FrogPilotPanel",
  "<b>The ID FrogPilot stores your device's data under.</b> Give it when you ask for a copy of your data or ask for it to be deleted. "
  "It is not the \"Dongle ID\" on the Device page, which is comma's."
);
const char *const DEVICE_ID_TITLE = QT_TRANSLATE_NOOP("FrogPilotPanel", "FrogPilot Device ID");

const char *const SHARE_DATA_DESCRIPTION = QT_TRANSLATE_NOOP(
  "FrogPilotPanel",
  "<b>Share your driving data to help make FrogPilot better on your car.</b> Drives shared by other owners helped tune FrogPilot. "
  "Sharing yours helps make your car, and others like it, drive more smoothly in future updates. "
  "It also helps find and fix problems, even ones nobody reports. "
  "And it helps get more features turned on for your model of car after real drives show they work.<br><br>"
  "When this is on, your device sends FrogPilot's developer a detailed log of every drive. "
  "Each log has your speed, steering, pedals, buttons, and each warning to pay attention. "
  "It also has the messages your car's computers send each other, and what openpilot, the driving system FrogPilot is built on, "
  "saw and decided, with any errors it had. "
  "What it saw is sent as lanes and cars, never as pictures.<br><br>"
  "Your device also sends your car's make and model, your FrogPilot settings, and your nearest large city, state, and country. "
  "It sends your driving stats since you installed FrogPilot too, such as distance, set speeds, and collision alerts.<br><br>"
  "To protect your privacy, FrogPilot removes data it does not need and all the personal details it can. "
  "Before a log is sent, your device removes video, sound, GPS location, your email, and the part of your VIN that only your car has. "
  "The part of your VIN that says what kind of car it is stays in. "
  "On cars where the removal could not be checked, such as MG and Nissan, GPS location or the full VIN could still get through. "
  "Speed and steering stay in, so someone who knows what city a drive was in could work out the route.<br><br>"
  "FrogPilot does not sell your data. The services used to build and run FrogPilot can handle parts of it. They are listed at FrogPilot.com/privacy. "
  "Logs are stored under your device's ID and deleted within 9 days of being sent. A copy the developer is still working with can stay longer. "
  "If you linked your device to a FrogPilot.com account, its logs are tied to that account, and your public profile shows a badge while they come in.<br><br>"
  "Everything is sent while your car is off. Logs also wait for Wi-Fi or Ethernet, because each hour of driving takes about 400 MB. "
  "A phone's hotspot counts as Wi-Fi and uses your phone's data unless it is marked as metered, which makes your device wait for other Wi-Fi. "
  "Android phones usually mark their own hotspot as metered. "
  "You can mark any hotspot as metered or unmetered yourself in your device's network settings. "
  "Everything except the logs takes almost no data and is sent over any connection, including a SIM card.<br><br>"
  "If you turn this off, FrogPilot works the same, but your drives stop helping future updates improve how your car drives. "
  "Sharing stops right away, and logs of drives made while this is off are never sent. "
  "FrogPilot's copies of your settings, stats, and city are deleted the next time your device connects to its server. "
  "Logs already sent are still deleted on the schedule above. "
  "Logs still waiting to be sent stay on your device until it needs the space, and are only sent if you turn this back on.<br><br>"
  "This switch does not change how your device signs in to FrogPilot's server, FrogPilot's software crash reports, or what your device sends to comma, the "
  "company that makes it. Learn more at FrogPilot.com/privacy."
);
const char *const SHARE_DATA_TITLE = QT_TRANSLATE_NOOP("FrogPilotPanel", "Help Improve FrogPilot");

class FrogPilotPanel : public QWidget {
  Q_OBJECT

public:
  explicit FrogPilotPanel(QWidget *parent);

  bool goBack();

protected:
  void hideEvent(QHideEvent *event) override;
  void showEvent(QShowEvent *event) override;

private:
  bool confirmDeveloper();
  bool needsStartingLevel();

  AbstractControl *newRow(const QJsonValue &row);
  AbstractControl *newSection(const QJsonValue &section);

  QLabel *newHeading(const QString &text);

  QPushButton *newActionButton(const QJsonValue &button);
  QPushButton *newButton(const QString &text);
  QPushButton *newPageButton(const QJsonArray &rows, const QString &text);
  QPushButton *newToggleButton(const QJsonValue &button);

  QScrollArea *scrollArea();

  void addList();
  void openPage(const QJsonArray &rows);
  void openUnseenDescriptions();
  void refresh();
  void runAction(const QString &action);
  void selectTuningLevel(int tuning_level);
  void showNotices();
  void updateToggles();
  void watchDescription(const QString &name, AbstractControl *row);

  Params params;

  QJsonArray seen_descriptions;

  QVector<FrogPilotListWidget *> lists;

  MultiButtonControl *tuning_level_control;
};
