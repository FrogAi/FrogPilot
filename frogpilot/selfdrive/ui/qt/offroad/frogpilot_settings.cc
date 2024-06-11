#include "frogpilot/selfdrive/ui/qt/offroad/frogpilot_settings.h"

#include <QCoreApplication>
#include <QJsonDocument>

#include "frogpilot/selfdrive/ui/frogpilot_stats.h"

// h, the driving that starts a device at a higher "Settings Level", as in the FrogPilot before this one
const int ADVANCED_FROGPILOT_HOURS = 100;
const int STANDARD_FROGPILOT_HOURS = 50;
const int STANDARD_OPENPILOT_HOURS = 100;

const QString ICONS_DIR = "../../frogpilot/selfdrive/assets/offroad/";

// The same as in frogpilot_variables.py
enum TuningLevel {
  MINIMAL = 0,
  STANDARD = 1,
  ADVANCED = 2,
  DEVELOPER = 3,
};

const std::vector<std::pair<TuningLevel, const char *>> TUNING_LEVELS = {
  {MINIMAL, QT_TRANSLATE_NOOP("FrogPilotPanel", "Minimal")},
  {STANDARD, QT_TRANSLATE_NOOP("FrogPilotPanel", "Standard")},
  {ADVANCED, QT_TRANSLATE_NOOP("FrogPilotPanel", "Advanced")},
  {DEVELOPER, QT_TRANSLATE_NOOP("FrogPilotPanel", "Developer")},
};

static TuningLevel get_starting_level() {
  // A lower level would hide a setting that was changed before the pick, and stop using it
  const int changed_level = uiState()->frogpilot_toggles["changed_level"].toInt();

  const double frogpilot_hours = get_stats()["FrogPilotSeconds"].toDouble() / (60 * 60);

  const QByteArray openpilot_stats = QByteArray::fromStdString(Params().get("ApiCache_DriveStats"));

  const double openpilot_hours = QJsonDocument::fromJson(openpilot_stats)["all"]["minutes"].toDouble() / 60;

  if (changed_level >= ADVANCED || frogpilot_hours >= ADVANCED_FROGPILOT_HOURS) {
    return ADVANCED;
  } else if (changed_level == STANDARD || frogpilot_hours >= STANDARD_FROGPILOT_HOURS || openpilot_hours >= STANDARD_OPENPILOT_HOURS) {
    return STANDARD;
  } else {
    return MINIMAL;
  }
}

static bool needs_restart(const QJsonValue &row) {
  for (const QJsonValue &child : row["rows"].toArray()) {
    if (needs_restart(child)) {
      return true;
    }
  }

  return row["needs_restart"].toBool();
}

FrogPilotPanel::FrogPilotPanel(QWidget *parent) : QWidget(parent) {
  QVBoxLayout *main_layout = new QVBoxLayout(this);
  main_layout->setMargin(0);

  seen_descriptions = QJsonDocument::fromJson(QByteArray::fromStdString(params.get("SeenDescriptions"))).array();

  addList();

  std::vector<QString> tuning_level_texts;
  for (const auto &[tuning_level, text] : TUNING_LEVELS) {
    tuning_level_texts.push_back(tr(text));
  }

  tuning_level_control = new MultiButtonControl(tr("Settings Level"),
                                                tr("<b>Choose how many of FrogPilot's settings you see, with FrogPilot's recommended values used for the "
                                                   "hidden ones.</b> Your choices stop being used while they're hidden, so switching levels can change how "
                                                   "openpilot drives or turn something you turned off back on. They come back when you choose a level that "
                                                   "shows them.<br><br>"
                                                   "Minimal - Only the basic settings, for when you're new to openpilot<br>"
                                                   "Standard - Adds more settings, for when you've driven with openpilot for a while<br>"
                                                   "Advanced - Adds finer control of driving, sounds, and the screen, for when you know how openpilot "
                                                   "drives your car<br>"
                                                   "Developer - Adds the rest, including gas, brake, and steering values that can make openpilot drive "
                                                   "unsafely if they're set wrong<br><br>"
                                                   "Default: Minimal, Standard, or Advanced, based on the driving hours and settings saved on "
                                                   "this device."),
                                                ICONS_DIR + "icon_tuning.svg", tuning_level_texts);
  lists.last()->addItem(tuning_level_control);

  watchDescription("TuningLevel", tuning_level_control);

  const std::string menu = util::read_file("../../frogpilot/selfdrive/ui/qt/offroad/frogpilot_menu.json");
  for (const QJsonValue &section : QJsonDocument::fromJson(QByteArray::fromStdString(menu)).array()) {
    lists.last()->addItem(newSection(section));
  }

  QObject::connect(tuning_level_control, &MultiButtonControl::buttonClicked, this, &FrogPilotPanel::selectTuningLevel);
  QObject::connect(uiState(), &UIState::frogpilotTogglesChanged, this, &FrogPilotPanel::updateToggles);
}

bool FrogPilotPanel::goBack() {
  if (lists.size() == 1) {
    return false;
  }

  FrogPilotListWidget *page = lists.takeLast();
  page->hide();
  page->deleteLater();

  lists.last()->show();

  openUnseenDescriptions();

  if (isVisible()) {
    // Each row closed its description as the page over it opened
    for (QLabel *label : lists.last()->shown_labels) {
      label->show();
    }

    // The place is out of reach until the page is as tall as it was
    QCoreApplication::sendPostedEvents(nullptr, QEvent::LayoutRequest);

    QScroller::scroller(scrollArea()->viewport())->stop();
    scrollArea()->verticalScrollBar()->setValue(lists.last()->scroll_position);
  }

  return true;
}

void FrogPilotPanel::hideEvent(QHideEvent *event) {
  while (lists.size() > 1) {
    goBack();
  }
}

void FrogPilotPanel::showEvent(QShowEvent *event) {
  refresh();

  if (seen_descriptions.isEmpty() || needsStartingLevel()) {
    // The notices wait for their answers, so the tab has to finish showing first
    QMetaObject::invokeMethod(this, &FrogPilotPanel::showNotices, Qt::QueuedConnection);
  } else {
    openUnseenDescriptions();
  }
}

bool FrogPilotPanel::confirmDeveloper() {
  return ConfirmationDialog(tr("Switch to \"Developer\"? It adds settings that can make openpilot drive unsafely if they're set wrong.<br><br>"
                               "If you've changed any of them before, your choices are used again. Choosing a lower level hides them and stops using them."),
                            tr("Switch"), tr("Cancel"), true, this).exec();
}

bool FrogPilotPanel::needsStartingLevel() {
  return !uiState()->scene.ignition && !params.getBool("TuningLevelConfirmed");
}

AbstractControl *FrogPilotPanel::newRow(const QJsonValue &row) {
  const QString description = tr(row["description"].toString().toUtf8());
  const QString key = row["key"].toString();
  const QString restart_text = TogglesPanel::tr(" Changing this setting will restart openpilot if the car is powered on.");
  const QString title = tr(row["title"].toString().toUtf8());

  const QJsonArray rows = row["rows"].toArray();

  QString icon;
  if (row["icon"].isString()) {
    icon = ICONS_DIR + row["icon"].toString();
  }

  AbstractControl *item;
  if (row["buttons"].isArray()) {
    QVector<QPushButton *> buttons;
    for (const QJsonValue &button : row["buttons"].toArray()) {
      buttons.append(newActionButton(button));
    }

    item = new FrogPilotButtonsControl(title, description, icon, buttons);
  } else if (row["value"].isString()) {
    item = new LabelControl(title, row["value"].toString(), description);
  } else if (key.isEmpty()) {
    item = new FrogPilotButtonsControl(title, description, icon, {newPageButton(rows, tr("MANAGE"))});
  } else if (row["kind"].toString() == "number") {
    item = new FrogPilotNumberControl(key, title, description, row["minimum"].toDouble(), row["maximum"].toDouble(), row["step"].toDouble(),
                                      tr(row["unit"].toString().toUtf8()), tr(row["zero_text"].toString().toUtf8()),
                                      tr(row["warning"].toString().toUtf8()), this);
  } else if (row["kind"].toString() == "picker") {
    item = new FrogPilotPickerControl(title, description + restart_text, row, this);
  } else {
    QVector<QPushButton *> buttons;
    for (const QJsonValue &button : row["toggles"].toArray()) {
      buttons.append(newToggleButton(button));
    }

    if (!rows.isEmpty()) {
      buttons.append(newPageButton(rows, tr("MANAGE")));
    }

    FrogPilotButtonsToggleControl *toggle = new FrogPilotButtonsToggleControl(key, title, description, icon, buttons);

    if (needs_restart(row)) {
      toggle->setDescription(description + restart_text);
      toggle->setEnabled(!uiState()->engaged());

      QObject::connect(uiState(), &UIState::engagedChanged, toggle, [toggle](bool engaged) {
        toggle->setEnabled(!engaged);
      });

      QObject::connect(toggle, &ToggleControl::toggleFlipped, [this]() {
        params.putBool("OnroadCycleRequested", true);
      });
    }

    item = toggle;
  }

  lists.last()->showWith(item, {row});

  if (key.isEmpty()) {
    watchDescription(row["title"].toString(), item);
  } else {
    watchDescription(key, item);
  }

  return item;
}

AbstractControl *FrogPilotPanel::newSection(const QJsonValue &section) {
  const QJsonArray pages = section["pages"].toArray();

  QVector<QPushButton *> buttons;
  for (const QJsonValue &page : pages) {
    buttons.append(newPageButton(page["rows"].toArray(), tr(page["button"].toString().toUtf8())));
  }

  AbstractControl *item = new FrogPilotButtonsControl(tr(section["title"].toString().toUtf8()), tr(section["description"].toString().toUtf8()),
                                                      ICONS_DIR + section["icon"].toString(), buttons);
  lists.last()->showWith(item, pages);

  watchDescription(section["title"].toString(), item);

  return item;
}

QLabel *FrogPilotPanel::newHeading(const QString &text) {
  QLabel *heading = new QLabel(text);
  heading->setFixedHeight(120);
  heading->setStyleSheet("font-size: 40px; font-weight: bold; color: grey;");

  return heading;
}

QPushButton *FrogPilotPanel::newActionButton(const QJsonValue &button) {
  const QString action = button["action"].toString();
  const QString confirm_text = tr(button["confirm_text"].toString().toUtf8());
  const QString question = tr(button["question"].toString().toUtf8());

  QPushButton *action_button = newButton(tr(button["button"].toString().toUtf8()));

  if (question.isEmpty()) {
    QObject::connect(action_button, &QPushButton::clicked, [=]() {
      runAction(action);
    });
  } else {
    action_button->setEnabled(!uiState()->scene.started);

    QObject::connect(uiState(), &UIState::offroadTransition, action_button, &QPushButton::setEnabled);

    QObject::connect(action_button, &QPushButton::clicked, [=]() {
      if (ConfirmationDialog::confirm(question, confirm_text, this)) {
        runAction(action);
      }
    });
  }

  return action_button;
}

QPushButton *FrogPilotPanel::newButton(const QString &text) {
  QPushButton *button = new QPushButton(text);
  button->setFixedHeight(100);
  button->setMinimumWidth(250);
  button->setStyleSheet(R"(
    QPushButton {
      padding: 0 25px;
      border-radius: 50px;
      font-size: 35px;
      font-weight: 500;
      color: #E4E4E4;
      background-color: #393939;
    }
    QPushButton:pressed {
      background-color: #4a4a4a;
    }
    QPushButton:checked:enabled {
      background-color: #178644;
    }
    QPushButton:checked:disabled {
      background-color: #99178644;
    }
    QPushButton:disabled {
      color: #33E4E4E4;
    }
  )");

  return button;
}

QPushButton *FrogPilotPanel::newPageButton(const QJsonArray &rows, const QString &text) {
  QPushButton *button = newButton(text);

  QObject::connect(button, &QPushButton::clicked, [=]() {
    openPage(rows);
  });

  lists.last()->showWith(button, rows);

  return button;
}

QPushButton *FrogPilotPanel::newToggleButton(const QJsonValue &button) {
  const std::string key = button["key"].toString().toStdString();

  QPushButton *toggle_button = newButton(tr(button["button"].toString().toUtf8()));
  toggle_button->setCheckable(true);
  toggle_button->setChecked(params.getBool(key));

  QObject::connect(toggle_button, &QPushButton::clicked, [=](bool checked) {
    params.putBool(key, checked);
  });

  return toggle_button;
}

QScrollArea *FrogPilotPanel::scrollArea() {
  return static_cast<QScrollArea *>(parentWidget()->parentWidget());
}

void FrogPilotPanel::addList() {
  lists.append(new FrogPilotListWidget(this));

  layout()->addWidget(lists.last());
}

void FrogPilotPanel::openPage(const QJsonArray &rows) {
  lists.last()->scroll_position = scrollArea()->verticalScrollBar()->value();

  lists.last()->shown_labels.clear();
  for (QLabel *label : lists.last()->findChildren<QLabel *>()) {
    if (label->isVisible()) {
      lists.last()->shown_labels.append(label);
    }
  }

  lists.last()->hide();

  addList();

  for (const QJsonValue &row : rows) {
    if (row["heading"].isString()) {
      lists.last()->addItem(newHeading(tr(row["heading"].toString().toUtf8())));
    } else {
      lists.last()->addItem(newRow(row));
    }
  }

  lists.last()->show();

  scrollArea()->verticalScrollBar()->setValue(0);

  // A switch that's on slides there when it first shows, and ignores taps until it's done
  for (QPropertyAnimation *slide : lists.last()->findChildren<QPropertyAnimation *>()) {
    slide->setCurrentTime(slide->duration());
  }

  openUnseenDescriptions();
}

void FrogPilotPanel::openUnseenDescriptions() {
  bool opened = false;

  for (const QString &name : lists.last()->unseen_rows.keys()) {
    if (lists.last()->unseen_rows[name]->isVisible()) {
      lists.last()->unseen_rows.take(name)->showDescriptionStart();

      seen_descriptions.append(name);

      opened = true;
    }
  }

  if (opened) {
    params.put("SeenDescriptions", QJsonDocument(seen_descriptions).toJson(QJsonDocument::Compact).toStdString());
  }
}

void FrogPilotPanel::refresh() {
  tuning_level_control->setCheckedButton(uiState()->frogpilot_toggles["tuning_level"].toInt());
}

void FrogPilotPanel::runAction(const QString &action) {
  if (action == "reset_stats") {
    reset_stats();
  } else if (action == "view_stats") {
    openPage(get_stats_rows(uiState()->frogpilot_toggles["stats"].toArray()));
  }
}

void FrogPilotPanel::selectTuningLevel(int tuning_level) {
  if (tuning_level != DEVELOPER || uiState()->frogpilot_toggles["tuning_level"].toInt() == DEVELOPER || confirmDeveloper()) {
    params.put("TuningLevel", std::to_string(tuning_level));
    params.putBool("TuningLevelConfirmed", true);

    request_toggles_update();
  } else {
    refresh();
  }
}

// A notice also closes when the tab does, and then comes back the next time
void FrogPilotPanel::showNotices() {
  if (needsStartingLevel()) {
    const TuningLevel starting_level = get_starting_level();

    if (!ConfirmationDialog::rich(tr("FrogPilot set your \"Settings Level\" to \"%1\", based on the driving hours and settings saved on this device. "
                                     "Change it at any time at the top of FrogPilot's settings.").arg(tr(TUNING_LEVELS[starting_level].second)), this)) {
      return;
    }

    selectTuningLevel(starting_level);
  }

  if (seen_descriptions.isEmpty()) {
    if (!ConfirmationDialog::rich(tr("Each setting shows the start of its description the first time you see it. "
                                     "Tap its name at any time to read the whole description, and tap again to close it."), this)) {
      return;
    }
  }

  openUnseenDescriptions();
}

void FrogPilotPanel::updateToggles() {
  refresh();

  if (isVisible()) {
    lists.last()->refresh();

    if (!seen_descriptions.isEmpty()) {
      openUnseenDescriptions();
    }
  }
}

void FrogPilotPanel::watchDescription(const QString &name, AbstractControl *row) {
  if (!row->getDescription().isEmpty() && !seen_descriptions.contains(name)) {
    lists.last()->unseen_rows[name] = row;
  }
}
