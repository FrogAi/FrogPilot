#include "catch2/catch.hpp"

#include <QDateTime>
#include <QDir>
#include <QFontDatabase>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QTemporaryDir>
#include <QTextDocument>

#include "selfdrive/ui/qt/qt_window.h"
#include "selfdrive/ui/qt/window.h"

#include "frogpilot/selfdrive/ui/frogpilot_stats.h"
#include "frogpilot/selfdrive/ui/qt/offroad/frogpilot_settings.h"
#include "frogpilot/selfdrive/ui/tests/english_translator.h"

const std::string GROUPED_KEY = "IsLdwEnabled";
const std::string NUMBER_KEY = "InitialCruiseSpeedKph";
const std::string PICK_KEY = "PickedCar";
const std::string RESTART_KEY = "OpenpilotEnabledToggle";
const std::string SCREEN_KEY = "RecordFront";
const std::string SWITCH_KEY = "DisengageOnAccelerator";

const QByteArray MENU = R"([
  {
    "description": "<b>About the section</b> The rest",
    "icon": "icon_tuning.svg",
    "pages": [
      {
        "button": "DRIVING",
        "rows": [
          {
            "description": "<b>About the switch</b>",
            "key": "DisengageOnAccelerator",
            "kind": "toggle",
            "rows": [
              {
                "description": "About the number",
                "key": "InitialCruiseSpeedKph",
                "kind": "number",
                "maximum": 1.5,
                "minimum": 0.0,
                "step": 0.05,
                "title": "Number",
                "unit": " s"
              },
              {
                "description": "About the restart",
                "key": "OpenpilotEnabledToggle",
                "kind": "toggle",
                "needs_restart": true,
                "title": "Restart"
              }
            ],
            "title": "Switched"
          },
          {
            "description": "About the group",
            "rows": [
              {
                "description": "About the grouped setting",
                "key": "IsLdwEnabled",
                "kind": "toggle",
                "title": "Grouped"
              }
            ],
            "title": "Group"
          }
        ]
      },
      {
        "button": "SCREEN",
        "rows": [
          {
            "description": "About the screen setting",
            "key": "RecordFront",
            "kind": "toggle",
            "title": "Screen"
          }
        ]
      }
    ],
    "title": "Section"
  }
])";

// Answers dialogs in turn, each once it's on the screen, since some only open after the tap that asks for them is over
struct Dialogs {
  Dialogs() {
    QObject::connect(&timer, &QTimer::timeout, [this]() {
      answer_open_dialog();
    });
  }

  void answer(bool confirm) {
    answers << confirm;
    timer.start();
  }

  void answer_open_dialog() {
    for (QWidget *widget : QApplication::topLevelWidgets()) {
      DialogBase *dialog = qobject_cast<DialogBase *>(widget);

      if (dialog != nullptr && dialog->isVisible()) {
        read(dialog);

        if (answers.size() == 1 && before_last_answer) {
          before_last_answer();
        }

        dialog->done(answers.takeFirst());

        break;
      }
    }

    if (answers.isEmpty()) {
      timer.stop();
    }
  }

  void read(DialogBase *dialog) {
    for (QLabel *label : dialog->findChildren<QLabel *>()) {
      shown << label->text();
    }

    for (QPushButton *button : dialog->findChildren<QPushButton *>()) {
      shown << button->text();
    }
  }

  QList<bool> answers;
  QStringList shown;

  QTimer timer;

  std::function<void()> before_last_answer;
};

struct Drive {
  Drive() {
    // A new publisher drops the readers an earlier test left, and they only come back when they next read
    QMetaObject::invokeMethod(uiState(), "update");
  }

  ~Drive() {
    set(false, false);
  }

  void set(bool started, bool engaged) {
    uiState()->scene.ignition = started;

    MessageBuilder controls_state_msg;
    controls_state_msg.initEvent().initControlsState().setEnabled(engaged);
    pm.send("controlsState", controls_state_msg);

    MessageBuilder device_state_msg;
    device_state_msg.initEvent().initDeviceState().setStarted(started);
    pm.send("deviceState", device_state_msg);

    QMetaObject::invokeMethod(uiState(), "update");
  }

  PubMaster pm{{"controlsState", "deviceState"}};
};

// The level picked and the descriptions that opened by themselves before, which is every one except where a case is about the first visit
struct EarlierVisit {
  explicit EarlierVisit(bool first_visit = false) {
    if (!first_visit) {
      Params().put("TuningLevel", "2");
      Params().putBool("TuningLevelConfirmed", true);

      QFile file("../../frogpilot/selfdrive/ui/qt/offroad/frogpilot_menu.json");
      file.open(QIODevice::ReadOnly);

      add(QJsonDocument::fromJson(file.readAll()).array());

      save();
    }
  }

  ~EarlierVisit() {
    Params().remove("SeenDescriptions");
    Params().remove("TuningLevel");
    Params().remove("TuningLevelConfirmed");
  }

  void add(const QJsonArray &rows) {
    for (const QJsonValue &row : rows) {
      names.append(row["key"]);
      names.append(row["title"]);

      add(row["pages"].toArray());
      add(row["rows"].toArray());
    }
  }

  void save() {
    Params().put("SeenDescriptions", QJsonDocument(names).toJson().toStdString());
  }

  QJsonArray names{"Distance Driven", "TuningLevel"};
};

// Stock's settings and main windows connect to these without a context object, so the windows earlier cases destroyed stay connected
struct StaleConnections {
  StaleConnections() {
    disconnect();
  }

  ~StaleConnections() {
    disconnect();
  }

  void disconnect() {
    QObject::disconnect(device(), &Device::interactiveTimeout, nullptr, nullptr);
    QObject::disconnect(uiState(), &UIState::engagedChanged, nullptr, nullptr);
    QObject::disconnect(uiState(), &UIState::offroadTransition, nullptr, nullptr);
  }
};

// The UI finds its assets, alerts, and menu from its own folder, and a stand-in menu needs a folder with the rest linked in
struct UIFolder {
  explicit UIFolder(const QByteArray &menu = "") {
    QDir root(QCoreApplication::applicationDirPath() + "/../../..");

    if (!menu.isEmpty()) {
      QDir stand_in(temp.path());
      stand_in.mkpath("frogpilot/selfdrive/ui/qt/offroad");
      stand_in.mkpath("selfdrive/ui");

      for (const QString &path : {"frogpilot/selfdrive/assets", "selfdrive/assets", "selfdrive/controls"}) {
        QFile::link(root.absoluteFilePath(path), stand_in.filePath(path));
      }

      QFile file(stand_in.filePath("frogpilot/selfdrive/ui/qt/offroad/frogpilot_menu.json"));
      file.open(QIODevice::WriteOnly);
      file.write(menu);

      root = stand_in;
    }

    QDir::setCurrent(root.filePath("selfdrive/ui"));
  }

  ~UIFolder() {
    QDir::setCurrent(cwd);
  }

  QString cwd = QDir::currentPath();

  QTemporaryDir temp;
};

QList<QAbstractButton *> tabs(SettingsWindow *settings) {
  return settings->findChild<QButtonGroup *>(QString(), Qt::FindDirectChildrenOnly)->buttons();
}

QPushButton *find_button(QWidget *widget, const QString &text) {
  for (QPushButton *button : widget->findChildren<QPushButton *>()) {
    if (button->text() == text) {
      return button;
    }
  }

  return nullptr;
}

// TUNING_LEVELS in frogpilot_variables.py, by number
QMap<int, QString> python_levels() {
  QFile file(QCoreApplication::applicationDirPath() + "/../../../frogpilot/common/frogpilot_variables.py");
  file.open(QIODevice::ReadOnly);

  QString table = QString(file.readAll()).section("TUNING_LEVELS = {", 1).section("}", 0, 0);

  QRegularExpressionMatchIterator entries = QRegularExpression("\"(\\w+)\": (\\d+)").globalMatch(table);

  QMap<int, QString> levels;
  while (entries.hasNext()) {
    QRegularExpressionMatch entry = entries.next();
    levels[entry.captured(2).toInt()] = entry.captured(1);
  }

  return levels;
}

// Settings Level, whichever rows are around it and whichever language it's in
MultiButtonControl *settings_level_row(QWidget *window) {
  return qobject_cast<MultiButtonControl *>(find_button(window, FrogPilotPanel::tr("Settings Level"))->parentWidget());
}

void flip(Toggle *toggle) {
  // A switch that's sliding ignores taps
  QPropertyAnimation *slide = toggle->findChild<QPropertyAnimation *>();
  slide->setCurrentTime(slide->duration());

  QMouseEvent tap(QEvent::MouseButtonRelease, toggle->rect().center(), Qt::LeftButton, Qt::NoButton, Qt::NoModifier);
  QCoreApplication::sendEvent(toggle, &tap);
}

void store(const std::string &key, MessageBuilder &msg) {
  kj::ArrayPtr<capnp::byte> bytes = msg.toBytes();
  Params().put(key, std::string(bytes.begin(), bytes.end()));
}

struct FrogPilotTab {
  explicit FrogPilotTab(const QByteArray &menu = "", bool first_visit = false) : ui_folder(menu), earlier_visit(first_visit) {
    // Unanswered, the question about sharing data takes the screen from the settings
    params.put("ShareFrogPilotData", "0");

    window.show();
    emit window.findChild<HomeWindow *>()->openSettings();
    tabs(settings).last()->click();

    // A new publisher drops the readers an earlier test left, and they only come back when they next read
    QMetaObject::invokeMethod(uiState(), "update");
  }

  ~FrogPilotTab() {
    for (const std::string &key : {GROUPED_KEY, NUMBER_KEY, PICK_KEY, SCREEN_KEY, SWITCH_KEY, std::string("ApiCache_DriveStats"),
                                   std::string("FrogPilotStats"), std::string("IsMetric"), std::string("ShareFrogPilotData")}) {
      params.remove(key);
    }
  }

  bool requested() {
    sm.update(0);

    return sm.updated("frogpilotUIRequest");
  }

  QString lit() {
    return names()[level_buttons->checkedId()];
  }

  // Empty until a level is picked
  QString saved() {
    if (params.getBool("TuningLevelConfirmed")) {
      return levels.value(std::atoi(params.get("TuningLevel").c_str()));
    } else {
      return "";
    }
  }

  QStringList names() {
    QStringList names;
    for (QAbstractButton *button : level_buttons->buttons()) {
      names << button->text().toUpper();
    }

    return names;
  }

  // The numbers "VIEW" opens
  QStringList stats() {
    visible_button("VIEW")->click();

    QStringList stats;
    for (LabelControl *row : panel->findChildren<LabelControl *>()) {
      if (row->isVisible()) {
        stats << row->findChildren<QLabel *>().last()->text();
      }
    }

    panel->goBack();

    return stats;
  }

  // The texts that can be seen and aren't buttons or titles
  QSet<QString> labels() {
    QSet<QString> labels;
    for (QLabel *label : panel->findChildren<QLabel *>()) {
      if (label->isVisible()) {
        labels << label->text();
      }
    }

    return labels;
  }

  // The buttons and titles that can be seen
  QSet<QString> texts() {
    QSet<QString> texts;
    for (QPushButton *button : panel->findChildren<QPushButton *>()) {
      if (button->isVisible()) {
        texts << button->text();
      }
    }

    return texts;
  }

  Toggle *toggle(const QString &title) {
    return visible_button(title)->parentWidget()->findChild<Toggle *>();
  }

  QPushButton *visible_button(const QString &text) {
    for (QPushButton *button : panel->findChildren<QPushButton *>()) {
      if (button->isVisible() && button->text() == text) {
        return button;
      }
    }

    return nullptr;
  }

  // A tap, and the slide it starts
  void flip(const QString &title) {
    Toggle *tapped = toggle(title);

    QMouseEvent tap(QEvent::MouseButtonRelease, tapped->rect().center(), Qt::LeftButton, Qt::NoButton, Qt::NoModifier);
    QCoreApplication::sendEvent(tapped, &tap);

    QPropertyAnimation *slide = tapped->findChild<QPropertyAnimation *>();
    slide->setCurrentTime(slide->duration());
  }

  // The set frogpilotd sends while this level is in force and these settings apply
  void send(const QString &level, const std::vector<std::string> &applying = {}, const QString &changed_level = "MINIMAL") {
    QJsonObject applies;
    for (const std::string &key : applying) {
      applies[QString::fromStdString(key)] = true;
    }

    QJsonArray stats{
      QJsonObject{{"heading", "Heading"}},
      QJsonObject{{"key", "CruiseSpeedTimes"}, {"kind", "set_speed"}},
      QJsonObject{{"key", "CurrentMonthsMeters"}, {"kind", "distance"}},
      QJsonObject{{"key", "FrogPilotDrives"}, {"kind", "count"}},
      QJsonObject{{"key", "FrogPilotMeters"}, {"kind", "distance"}, {"title", "Distance Driven"}},
      QJsonObject{{"key", "FrogPilotSeconds"}, {"kind", "time"}},
      QJsonObject{{"key", "MaxAcceleration"}, {"kind", "acceleration"}},
      QJsonObject{{"key", "PersonalityTimes"}, {"kind", "time_share"}, {"names", QJsonArray{"Relaxed"}}},
      QJsonObject{{"key", "StandstillTime"}, {"kind", "time_share"}},
      QJsonObject{{"key", "TotalEvents"}, {"kind", "count"}, {"names", QJsonArray{"fcw", "stockAeb"}}},
    };

    QJsonObject toggles{{"applies", applies}, {"changed_level", levels.key(changed_level)}, {"stats", stats}, {"tuning_level", levels.key(level)}};

    MessageBuilder msg;
    msg.initEvent().initFrogpilotToggles().setToggles(QJsonDocument(toggles).toJson().toStdString());
    pm.send("frogpilotToggles", msg);

    QMetaObject::invokeMethod(uiState(), "update");
  }

  void tap(const QString &level) {
    level_buttons->buttons()[names().indexOf(level)]->click();
  }

  QMap<int, QString> levels = python_levels();

  StaleConnections stale_connections;
  UIFolder ui_folder;
  EarlierVisit earlier_visit;
  EnglishTranslator english_translator;
  MainWindow window;
  Params params;

  PubMaster pm{{"frogpilotToggles"}};
  SubMaster sm{{"frogpilotUIRequest"}};

  FrogPilotPanel *panel = window.findChild<FrogPilotPanel *>();
  SettingsWindow *settings = window.findChild<SettingsWindow *>();

  QButtonGroup *level_buttons = settings_level_row(settings)->findChild<QButtonGroup *>();
};

// The "VEHICLE SETTINGS" page, with the first car of the first make to pick
struct CarPage : FrogPilotTab {
  CarPage() {
    QFile file("../../frogpilot/selfdrive/ui/qt/offroad/frogpilot_car_picks.json");
    file.open(QIODevice::ReadOnly);

    const QJsonValue group = QJsonDocument::fromJson(file.readAll()).array().first();

    make = group["name"].toString();
    pick = group["options"][0].toObject();
    name = pick["name"].toString();

    params.remove("OnroadCycleRequested");
    params.remove(PICK_KEY);

    // The window closes its settings when a drive starts
    stale_connections.disconnect();

    send("ADVANCED", {PICK_KEY});
  }

  // Each tap comes from a timer, since a list that's open waits for its answer
  void choose(const QStringList &texts) {
    tap_in_list(texts);

    visible_button("SELECT")->click();

    // Uses up a tap whose list never opened
    QCoreApplication::processEvents();
  }

  QJsonObject saved_pick() {
    return QJsonDocument::fromJson(QByteArray::fromStdString(params.get(PICK_KEY))).object();
  }

  void tap_in_list(const QStringList &texts) {
    QTimer::singleShot(0, [this, texts]() {
      for (QWidget *widget : QApplication::topLevelWidgets()) {
        MultiOptionDialog *list = qobject_cast<MultiOptionDialog *>(widget);

        if (list != nullptr && list->isVisible()) {
          lit_option = "";
          for (QPushButton *button : list->findChildren<QPushButton *>()) {
            if (button->isChecked()) {
              lit_option = button->text();
            }
          }

          if (texts.size() > 1) {
            tap_in_list(texts.mid(1));
          }

          find_button(list, texts.first())->click();
        }
      }
    });
  }

  QString lit_option;
  QString make;
  QString name;

  QJsonObject pick;
};

TEST_CASE("DevicePanel: reset calibration") {
  const std::vector<std::string> learned = {"CalibrationParams", "LiveDelay", "LiveParameters", "LiveTorqueParameters"};

  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Dialogs dialogs;
  Params params;
  params.remove("OnroadCycleRequested");

  DevicePanel panel(nullptr);
  QPushButton *button = find_button(&panel, "RESET");

  Drive drive;

  for (const std::string &key : learned) {
    params.put(key, "{}");
  }

  drive.set(true, true);
  dialogs.answer(true);
  button->click();

  REQUIRE(dialogs.shown.contains("Disengage to Reset Calibration"));
  REQUIRE_FALSE(params.get("LiveParameters").empty());

  drive.set(true, false);
  dialogs.answer(true);
  button->click();

  for (const std::string &key : learned) {
    CAPTURE(key);
    REQUIRE(params.get(key).empty());
  }

  REQUIRE(params.getBool("OnroadCycleRequested"));
  REQUIRE(qobject_cast<ButtonControl *>(button->parentWidget())->getDescription().contains("Steering lag calibration is 0% complete"));

  // The running processes save what they learned once more before the restart
  params.put("LiveParameters", "{}");
  drive.set(false, false);

  REQUIRE(params.get("LiveParameters").empty());

  // What the next drive learns stays
  params.put("LiveParameters", "{}");
  drive.set(true, false);
  drive.set(false, false);

  REQUIRE_FALSE(params.get("LiveParameters").empty());
}

TEST_CASE("DevicePanel: steering learned") {
  auto [used, points, torque_percent, torque_shown] = GENERATE(table<bool, int, int, bool>({
    {false, 2000, 60, false},
    {true, 0, 0, true},
    {true, 2000, 0, false},
    {true, 2000, 60, true},
  }));

  MessageBuilder lag_msg;
  lag_msg.initEvent().initLiveDelay().setCalPerc(40);
  store("LiveDelay", lag_msg);

  MessageBuilder torque_msg;
  cereal::LiveTorqueParametersData::Builder torque = torque_msg.initEvent().initLiveTorqueParameters();
  torque.setCalPerc(torque_percent);
  torque.setTotalBucketPoints(points);
  torque.setUseParams(used);
  store("LiveTorqueParameters", torque_msg);

  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  DevicePanel panel(nullptr);
  ButtonControl *row = qobject_cast<ButtonControl *>(find_button(&panel, "RESET")->parentWidget());
  emit row->showDescriptionEvent();

  CAPTURE(points, torque_percent, used);
  REQUIRE(row->getDescription().contains("Steering lag calibration is 40% complete"));
  REQUIRE(row->getDescription().contains(QString("Steering torque response calibration is %1% complete").arg(torque_percent)) == torque_shown);
}

TEST_CASE("FrogPilotPanel: Developer") {
  auto [in_force, confirm, asked, lit, saved] = GENERATE(table<QString, bool, bool, QString, QString>({
    {"DEVELOPER", false, false, "DEVELOPER", "DEVELOPER"},
    {"STANDARD", false, true, "STANDARD", "ADVANCED"},
    {"STANDARD", true, true, "DEVELOPER", "DEVELOPER"},
  }));

  FrogPilotTab tab;
  tab.send(in_force);

  Dialogs dialogs;
  dialogs.answer(confirm);
  tab.tap("DEVELOPER");

  CAPTURE(confirm, in_force.toStdString());
  REQUIRE(dialogs.shown.contains("Cancel") == asked);
  REQUIRE(dialogs.shown.contains("Switch") == asked);
  REQUIRE(tab.lit() == lit);
  REQUIRE(tab.saved() == saved);
}

TEST_CASE("FrogPilotPanel: car pick") {
  CarPage page;
  page.params.put("Offroad_PickCar", "{}");
  page.visible_button("VEHICLE SETTINGS")->click();

  page.choose({page.make, "Select", page.name, "Select"});

  REQUIRE(page.saved_pick() == page.pick);
  REQUIRE(page.params.get("Offroad_PickCar").empty());
  REQUIRE(page.params.getBool("OnroadCycleRequested"));
  REQUIRE(page.labels().contains(page.name));

  page.choose({page.make, "Select", "Cancel"});

  REQUIRE(page.lit_option == page.name);

  page.params.remove("OnroadCycleRequested");
  page.choose({"Detect automatically", "Select"});

  REQUIRE(page.params.get(PICK_KEY).empty());
  REQUIRE(page.params.getBool("OnroadCycleRequested"));
  REQUIRE(page.labels().contains("Detect automatically"));
}

TEST_CASE("FrogPilotPanel: car pick engaged") {
  CarPage page;
  page.visible_button("VEHICLE SETTINGS")->click();

  Drive drive;
  drive.set(true, false);

  QTimer::singleShot(0, [&drive]() {
    drive.set(true, true);
  });
  page.choose({page.make, "Select", page.name, "Select"});

  REQUIRE(page.params.get(PICK_KEY).empty());
  REQUIRE_FALSE(page.visible_button("SELECT")->isEnabled());

  drive.set(true, false);

  REQUIRE(page.visible_button("SELECT")->isEnabled());
}

TEST_CASE("FrogPilotPanel: car pick renamed") {
  CarPage page;
  page.params.put(PICK_KEY, QJsonDocument(QJsonObject{{"name", page.name}, {"platform", "OLD_PLATFORM"}}).toJson().toStdString());
  page.visible_button("VEHICLE SETTINGS")->click();

  REQUIRE(page.labels().contains(page.name));

  page.choose({page.make, "Select", page.name, "Select"});

  REQUIRE(page.saved_pick() == page.pick);
}

TEST_CASE("FrogPilotPanel: car pick unchanged") {
  CarPage page;
  page.visible_button("VEHICLE SETTINGS")->click();

  const std::vector<QStringList> cases = {
    {page.make, "Cancel"},
    {page.make, "Select", page.name, "Cancel"},
    {"Detect automatically", "Select"},
  };

  for (const QStringList &texts : cases) {
    page.choose(texts);

    CAPTURE(texts.join(", ").toStdString());
    REQUIRE(page.params.get(PICK_KEY).empty());
    REQUIRE_FALSE(page.params.getBool("OnroadCycleRequested"));
  }
}

TEST_CASE("FrogPilotPanel: descriptions after going back") {
  FrogPilotTab tab(MENU, true);
  tab.params.putBool("TuningLevelConfirmed", true);
  tab.params.putBool(SWITCH_KEY, true);
  tab.send("ADVANCED", {NUMBER_KEY, SWITCH_KEY});

  Dialogs dialogs;
  dialogs.answer(true);
  QCoreApplication::processEvents();

  tab.visible_button("DRIVING")->click();
  tab.visible_button("MANAGE")->click();

  // A row that only shows on the page under this one
  tab.send("ADVANCED", {GROUPED_KEY, NUMBER_KEY, SWITCH_KEY});
  tab.panel->goBack();

  REQUIRE(tab.labels().contains("About the group"));
  REQUIRE(tab.labels().contains("<b>About the switch</b>"));

  tab.panel->goBack();

  REQUIRE(tab.labels().contains("<b>About the section</b>"));

  tab.visible_button("DRIVING")->click();
  tabs(tab.settings).first()->click();
  tabs(tab.settings).last()->click();

  REQUIRE_FALSE(tab.labels().contains("<b>About the section</b>"));
}

TEST_CASE("FrogPilotPanel: descriptions first visit") {
  const QString start = "<b>About the section</b>";
  const QString whole = "<b>About the section</b> The rest";

  FrogPilotTab tab(MENU, true);
  tab.params.putBool("TuningLevelConfirmed", true);
  tab.send("ADVANCED", {SWITCH_KEY});

  // The tab closes over the notice, so it comes back
  QMetaObject::invokeMethod(tabs(tab.settings).first(), &QAbstractButton::click, Qt::QueuedConnection);
  QCoreApplication::processEvents();

  REQUIRE(tab.params.get("SeenDescriptions").empty());

  Dialogs dialogs;
  dialogs.answer(true);
  tabs(tab.settings).last()->click();
  QCoreApplication::processEvents();

  REQUIRE_FALSE(dialogs.shown.isEmpty());

  for (const QSet<QString> &shown : {QSet<QString>{start}, QSet<QString>{whole}, QSet<QString>{}}) {
    REQUIRE((tab.labels() & QSet<QString>{start, whole}) == shown);

    tab.visible_button("Section")->click();
  }

  tab.visible_button("DRIVING")->click();

  REQUIRE(tab.labels().contains("<b>About the switch</b>"));

  // A row that only shows once the page is open
  tab.send("ADVANCED", {GROUPED_KEY, SWITCH_KEY});

  REQUIRE(tab.labels().contains("About the group"));

  tab.panel->goBack();
  tab.visible_button("DRIVING")->click();

  REQUIRE_FALSE(tab.labels().contains("<b>About the switch</b>"));

  const QJsonArray saved = QJsonDocument::fromJson(QByteArray::fromStdString(tab.params.get("SeenDescriptions"))).array();
  REQUIRE(saved == QJsonArray{"Section", "TuningLevel", QString::fromStdString(SWITCH_KEY), "Group"});
}

TEST_CASE("FrogPilotPanel: every language") {
  StaleConnections stale_connections;
  UIFolder ui_folder;
  EarlierVisit earlier_visit;
  EnglishTranslator english_translator;

  // Drops the stand-ins earlier cases were given for fonts that weren't loaded yet
  QFontDatabase::addApplicationFont("../assets/fonts/Inter-Regular.ttf");
  QFontDatabase::removeAllApplicationFonts();

  for (const QString &language : getSupportedLanguages()) {
    CAPTURE(language.toStdString());

    QTranslator catalog;
    REQUIRE(catalog.load(ASSET_PATH + language));
    QCoreApplication::installTranslator(&catalog);

    MainWindow window;
    window.setFixedSize(DEVICE_SCREEN_SIZE);
    window.show();
    emit window.findChild<HomeWindow *>()->openSettings();

    // The last one, since stock's shortcuts open its tabs by number
    QAbstractButton *tab = tabs(window.findChild<SettingsWindow *>()).last();
    tab->click();
    QCoreApplication::processEvents();

    MultiButtonControl *row = settings_level_row(&window);

    QWidget *view = row->parentWidget()->parentWidget()->parentWidget();

    REQUIRE(tab->text() == "FrogPilot");
    REQUIRE_FALSE(row->icon_pixmap.isNull());

    for (QPushButton *label : row->findChildren<QPushButton *>()) {
      CAPTURE(label->text().toStdString());
      REQUIRE(label->width() >= label->sizeHint().width());
      REQUIRE(label->mapTo(view, label->rect().topRight()).x() < view->width());
    }
  }
}

TEST_CASE("FrogPilotPanel: level shown") {
  FrogPilotTab tab;

  REQUIRE(tab.names() == QStringList(tab.levels.values()));

  for (const QString &level : tab.levels) {
    tab.send(level);

    CAPTURE(level.toStdString());
    REQUIRE(tab.lit() == level);
  }
}

TEST_CASE("FrogPilotPanel: level tapped") {
  FrogPilotTab tab;
  tab.send("DEVELOPER");
  tab.tap("STANDARD");

  REQUIRE(tab.requested());
  REQUIRE(tab.saved() == "STANDARD");

  // frogpilotd sends the old level until it has worked out the new one
  tab.send("DEVELOPER");

  REQUIRE(tab.lit() == "STANDARD");

  // A level it never took isn't lit once the tab is opened again
  tabs(tab.settings).first()->click();
  tabs(tab.settings).last()->click();

  REQUIRE(tab.lit() == "DEVELOPER");
}

TEST_CASE("FrogPilotPanel: number") {
  auto [stored, button, saved, text] = GENERATE(table<std::string, int, std::string, QString>({
    {"1.42", 1, "1.47", "1.47 s"},
    {"1.5", 1, "1.5", "1.50 s"},
    {"9.0", 0, "1.45", "1.45 s"},
    {"0.0", 0, "0.0", "0.00 s"},
  }));

  FrogPilotTab tab(MENU);
  tab.params.put(NUMBER_KEY, stored);
  tab.params.putBool(SWITCH_KEY, true);
  tab.send("ADVANCED", {NUMBER_KEY, SWITCH_KEY});

  tab.visible_button("DRIVING")->click();
  tab.visible_button("MANAGE")->click();

  FrogPilotNumberControl *control = tab.panel->findChild<FrogPilotNumberControl *>();
  control->findChildren<QPushButton *>()[button + 1]->click();

  CAPTURE(button, stored);
  REQUIRE(tab.params.get(NUMBER_KEY) == stored);
  REQUIRE(control->findChildren<QLabel *>().last()->text() == text);

  tab.panel->goBack();

  REQUIRE(tab.params.get(NUMBER_KEY) == saved);
  REQUIRE(tab.requested() == (saved != stored));
}

TEST_CASE("FrogPilotPanel: number description") {
  FrogPilotNumberControl control(QString::fromStdString(NUMBER_KEY), "", "About the number", 0., 10., 5., "");
  control.show();
  control.showDescription();
  control.hide();

  REQUIRE(control.findChildren<QLabel *>()[2]->isHidden());
}

TEST_CASE("FrogPilotPanel: number held") {
  Params params;
  params.put(NUMBER_KEY, "0");

  FrogPilotNumberControl control(QString::fromStdString(NUMBER_KEY), "", "", 0., 1.5, 0.05, "");
  control.show();

  QLabel *label = control.findChildren<QLabel *>().last();
  QPushButton *button = control.findChildren<QPushButton *>().last();

  QMouseEvent double_press(QEvent::MouseButtonDblClick, button->rect().center(), Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
  QMouseEvent lift(QEvent::MouseButtonRelease, button->rect().center(), Qt::LeftButton, Qt::NoButton, Qt::NoModifier);
  QMouseEvent press(QEvent::MouseButtonPress, button->rect().center(), Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);

  QCoreApplication::sendEvent(button, &press);

  // What Qt does each time a held button repeats
  for (const QString &text : {"0.05", "0.10", "0.15", "0.20", "0.25", "0.30", "0.35", "0.40", "0.45", "0.50", "0.75", "1.00"}) {
    emit button->clicked();

    REQUIRE(label->text() == text);
  }

  QCoreApplication::processEvents();

  REQUIRE(params.get(NUMBER_KEY) == "0");

  QCoreApplication::sendEvent(button, &lift);
  QCoreApplication::processEvents();

  REQUIRE(label->text() == "1.00");
  REQUIRE(params.get(NUMBER_KEY) == "1.00");

  // A finger that slides off lifts without a click
  QCoreApplication::sendEvent(button, &press);
  emit button->clicked();
  button->setDown(false);

  QCoreApplication::sendEvent(button, &double_press);
  QCoreApplication::sendEvent(button, &lift);
  QCoreApplication::processEvents();

  REQUIRE(label->text() == "1.10");
  REQUIRE(params.get(NUMBER_KEY) == "1.10");

  QCoreApplication::sendEvent(button, &press);

  // The limit turns the button off while it's held
  while (button->isEnabled()) {
    emit button->clicked();
  }

  QCoreApplication::sendEvent(button, &lift);
  QCoreApplication::processEvents();

  REQUIRE(params.get(NUMBER_KEY) == "1.50");
}

TEST_CASE("FrogPilotPanel: number hidden twice") {
  Params params;
  params.put(NUMBER_KEY, "0");

  FrogPilotNumberControl control(QString::fromStdString(NUMBER_KEY), "", "", 0., 10., 5., "");
  control.show();
  control.findChildren<QPushButton *>().last()->click();
  control.hide();

  params.put(NUMBER_KEY, "0");

  QHideEvent event;
  QCoreApplication::sendEvent(&control, &event);

  REQUIRE(params.get(NUMBER_KEY) == "0");
}

TEST_CASE("FrogPilotPanel: number left alone") {
  auto [stored, saved] = GENERATE(table<std::string, std::string>({
    {"4.921259842519684", "4.921259842519684"},
    {"900", "300"},
  }));

  Params params;
  params.put(NUMBER_KEY, stored);

  FrogPilotNumberControl control(QString::fromStdString(NUMBER_KEY), "", "", 0., 300., 30., "");
  control.show();
  control.hide();

  REQUIRE(params.get(NUMBER_KEY) == saved);
}

TEST_CASE("FrogPilotPanel: number text") {
  auto [stored, minimum, maximum, step, text] = GENERATE(table<std::string, double, double, double, std::string>({
    {"-0.1", -0.3, 0., 0.1, "0.0"},
    {"0", 0., 10., 5., "5"},
  }));

  Params params;
  params.put(NUMBER_KEY, stored);

  FrogPilotNumberControl control(QString::fromStdString(NUMBER_KEY), "", "", minimum, maximum, step, "%");
  control.show();
  control.findChildren<QPushButton *>().last()->click();
  control.hide();

  REQUIRE(params.get(NUMBER_KEY) == text);
}

TEST_CASE("FrogPilotPanel: number warning") {
  FrogPilotTab tab(QByteArray(MENU).replace(R"("unit": " s")", R"("unit": " s", "warning": "Careful")"));
  tab.params.put(NUMBER_KEY, "0.0");
  tab.params.putBool(SWITCH_KEY, true);
  tab.send("ADVANCED", {NUMBER_KEY, SWITCH_KEY});

  tab.visible_button("DRIVING")->click();
  tab.visible_button("MANAGE")->click();

  FrogPilotNumberControl *control = tab.panel->findChild<FrogPilotNumberControl *>();

  QLabel *label = control->findChildren<QLabel *>().last();
  QPushButton *button = control->findChildren<QPushButton *>().last();

  Dialogs dialogs;

  dialogs.answer(true);

  // What Qt does each time a held button repeats
  button->setDown(true);
  emit button->clicked();

  REQUIRE(dialogs.shown.isEmpty());

  // And when it's let go
  button->setDown(false);
  emit button->clicked();

  REQUIRE(dialogs.shown.contains("Careful"));
  REQUIRE(label->text() == "0.00 s");

  button->click();

  REQUIRE(label->text() == "0.05 s");
}

TEST_CASE("FrogPilotPanel: place after going back") {
  FrogPilotTab tab(MENU);
  tab.window.setFixedSize(DEVICE_SCREEN_SIZE.width(), 250);
  tab.send("ADVANCED", {GROUPED_KEY, NUMBER_KEY, SWITCH_KEY});

  tab.visible_button("Settings Level")->click();
  QCoreApplication::processEvents();

  QScrollArea *scroll_area = static_cast<QScrollArea *>(tab.panel->parentWidget()->parentWidget());
  QScrollBar *scroll_bar = scroll_area->verticalScrollBar();

  const int place = scroll_bar->maximum();
  scroll_bar->setValue(place);

  tab.visible_button("DRIVING")->click();
  QCoreApplication::processEvents();

  REQUIRE(scroll_bar->maximum() > 0);
  REQUIRE(scroll_bar->value() == 0);

  // The page is left while it still glides
  QScroller::scroller(scroll_area->viewport())->scrollTo(QPointF(0, scroll_bar->maximum()), 200);
  while (scroll_bar->value() == 0) {
    QCoreApplication::processEvents();
  }

  tab.panel->goBack();

  QThread::msleep(50);
  QCoreApplication::processEvents();

  REQUIRE(scroll_bar->value() == place);
}

TEST_CASE("FrogPilotPanel: reset stats") {
  FrogPilotTab tab;
  tab.params.put("FrogPilotStats", R"({"FrogPilotDrives": 1204, "FrogPilotMeters": 24633000, "LaterCount": 5, "StatsMoveId": "move"})");
  tab.send("ADVANCED");

  // The window closes its settings when a drive starts
  tab.stale_connections.disconnect();

  Dialogs dialogs;
  Drive drive;
  drive.set(true, false);
  tab.visible_button("DATA")->click();

  REQUIRE(tab.stats().contains("1,204"));

  tab.visible_button("RESET")->click();

  REQUIRE(dialogs.shown.isEmpty());

  drive.set(false, false);

  for (bool confirmed : {false, true}) {
    dialogs.answer(confirmed);
    tab.visible_button("RESET")->click();

    CAPTURE(confirmed);
    REQUIRE(tab.stats().contains("1,204") != confirmed);
  }

  REQUIRE(dialogs.shown.contains("Reset"));
  REQUIRE(tab.stats() == QStringList({"--", "0 mile(s)", "0", "0 mile(s)", "0 minute(s)", "0.00 m/s²", "0 minute(s) (0%)", "0 minute(s) (0%)", "0"}));
  REQUIRE(tab.params.get("FrogPilotStats") == R"({"StatsMoveId":"move"})");
}

TEST_CASE("FrogPilotPanel: restart") {
  FrogPilotTab tab(MENU);
  tab.params.putBool(SWITCH_KEY, true);
  tab.params.remove("OnroadCycleRequested");
  tab.send("ADVANCED", {RESTART_KEY, SWITCH_KEY});

  // The window closes its settings when a drive starts
  tab.stale_connections.disconnect();

  Drive drive;
  drive.set(true, true);
  tab.visible_button("DRIVING")->click();

  // A switch that's sliding ignores taps
  REQUIRE(tab.toggle("Switched")->findChild<QPropertyAnimation *>()->state() == QAbstractAnimation::Stopped);
  REQUIRE_FALSE(tab.toggle("Switched")->getEnabled());

  drive.set(true, false);

  REQUIRE(tab.toggle("Switched")->getEnabled());

  tab.flip("Switched");

  REQUIRE_FALSE(tab.params.getBool(SWITCH_KEY));
  REQUIRE(tab.params.getBool("OnroadCycleRequested"));
}

TEST_CASE("FrogPilotPanel: rows shown") {
  FrogPilotTab tab(MENU);

  const QSet<QString> section = {"DRIVING", "SCREEN", "Section"};
  const std::vector<std::tuple<std::vector<std::string>, QSet<QString>, QSet<QString>>> cases = {
    {{GROUPED_KEY, NUMBER_KEY, RESTART_KEY, SCREEN_KEY, SWITCH_KEY}, section, {"Group", "MANAGE", "Switched"}},
    {{NUMBER_KEY, SWITCH_KEY}, {"DRIVING", "Section"}, {"MANAGE", "Switched"}},
    {{SWITCH_KEY}, {"DRIVING", "Section"}, {"Switched"}},
  };

  for (const auto &[applying, first_screen, page] : cases) {
    tab.send("ADVANCED", applying);

    CAPTURE(applying);
    REQUIRE((tab.texts() & section) == first_screen);

    tab.visible_button("DRIVING")->click();

    REQUIRE(tab.texts() == page);

    tab.panel->goBack();
  }

  tab.send("ADVANCED");

  REQUIRE_FALSE(tab.texts().intersects(section));
}

TEST_CASE("FrogPilotPanel: starting level") {
  auto [frogpilot_seconds, openpilot_minutes, changed_level, level] = GENERATE(table<int, int, QString, QString>({
    {50 * 60 * 60 - 1, 100 * 60 - 1, "MINIMAL", "Minimal"},
    {50 * 60 * 60 - 1, 100 * 60, "MINIMAL", "Standard"},
    {50 * 60 * 60, 100 * 60 - 1, "MINIMAL", "Standard"},
    {100 * 60 * 60 - 1, 100 * 60 - 1, "MINIMAL", "Standard"},
    {100 * 60 * 60, 100 * 60 - 1, "MINIMAL", "Advanced"},
    {0, 0, "STANDARD", "Standard"},
    {0, 0, "ADVANCED", "Advanced"},
  }));

  Dialogs dialogs;

  FrogPilotTab tab(MENU, true);
  tab.params.put("ApiCache_DriveStats", QString("{\"all\": {\"minutes\": %1}}").arg(openpilot_minutes).toStdString());
  tab.params.put("FrogPilotStats", QString("{\"FrogPilotSeconds\": %1}").arg(frogpilot_seconds).toStdString());
  tab.send("ADVANCED", {}, changed_level);

  // The tab closes over the notice, so it comes back
  QMetaObject::invokeMethod(tabs(tab.settings).first(), &QAbstractButton::click, Qt::QueuedConnection);
  QCoreApplication::processEvents();

  CAPTURE(changed_level.toStdString(), frogpilot_seconds, openpilot_minutes);
  REQUIRE(tab.saved().isEmpty());

  dialogs.answer(true);
  dialogs.answer(true);
  tabs(tab.settings).last()->click();
  QCoreApplication::processEvents();

  REQUIRE_FALSE(dialogs.shown.filter("\"" + level + "\"").isEmpty());
  REQUIRE_FALSE(dialogs.shown.filter("start of its description").isEmpty());
  REQUIRE(tab.requested());
  REQUIRE(tab.saved() == level.toUpper());
}

TEST_CASE("FrogPilotPanel: starting level ignition") {
  FrogPilotTab tab(MENU, true);
  uiState()->scene.ignition = true;

  Dialogs dialogs;
  dialogs.answer(true);
  QCoreApplication::processEvents();

  REQUIRE(dialogs.shown.filter("Settings Level").isEmpty());
  REQUIRE(tab.saved().isEmpty());

  uiState()->scene.ignition = false;
}

TEST_CASE("FrogPilotPanel: stats page") {
  const QString stats = R"({
    "CruiseSpeedTimes": {"28.89": 57600, "29.06": 50400, "29.17": 43200, "31.29": 72000},
    "CurrentMonthsMeters": 500000,
    "FrogPilotMeters": 1609344,
    "FrogPilotSeconds": 4320000,
    "MaxAcceleration": 1.98,
    "Month": %1,
    "PersonalityTimes": {"Later": 3600, "Relaxed": 147600},
    "StandstillTime": 2520,
    "TotalEvents": {"fcw": 1, "later": 7, "stockAeb": 2},
    "TrackedTime": 1845000
  })";

  FrogPilotTab tab;
  tab.params.put("FrogPilotStats", stats.arg(QDateTime::currentDateTimeUtc().date().month()).toStdString());
  tab.send("ADVANCED");
  tab.visible_button("DATA")->click();

  REQUIRE(tab.stats() == QStringList({"65 mph (42 hour(s))", "311 mile(s)", "0", "1,000 mile(s)", "1,200 hour(s)", "1.98 m/s²",
                                      "41 hour(s) (8%)", "42 minute(s) (0%)", "3"}));

  tab.visible_button("VIEW")->click();
  tab.visible_button("Distance Driven")->click();

  REQUIRE(tab.labels().contains("Heading"));
  REQUIRE(tab.labels().contains("That is 4% of the way around the Earth."));

  tab.panel->goBack();

  SwappedMarksTranslator swapped_marks_translator;
  tab.params.put("FrogPilotStats", stats.arg(0).toStdString());
  tab.params.putBool("IsMetric", true);

  REQUIRE(tab.stats() == QStringList({"105 km/h (26 hour(s))", "0 km", "0", "1.609 km", "1.200 hour(s)", "1,98 m/s²",
                                      "41 hour(s) (8%)", "42 minute(s) (0%)", "3"}));
}

TEST_CASE("FrogPilotPanel: switch") {
  FrogPilotTab tab(MENU);
  tab.params.put(NUMBER_KEY, "1.0");
  tab.params.putBool(SWITCH_KEY, false);
  tab.send("ADVANCED", {NUMBER_KEY, SWITCH_KEY});

  tab.visible_button("DRIVING")->click();
  tab.visible_button("MANAGE")->click();

  REQUIRE_FALSE(tab.texts().contains("Number"));

  for (bool on : {true, false}) {
    tab.flip("Switched");
    tab.visible_button("MANAGE")->click();

    CAPTURE(on);
    REQUIRE(tab.params.get(NUMBER_KEY) == "1.0");
    REQUIRE(tab.params.getBool(SWITCH_KEY) == on);
    REQUIRE(tab.texts().contains("Number") == on);

    tab.panel->goBack();
  }
}

TEST_CASE("FrogPilotPanel: toggle buttons") {
  FrogPilotTab tab(QByteArray(MENU).replace(R"("title": "Screen")", R"("title": "Screen", "toggles": [{"button": "Tapped", "key": "IsLdwEnabled"}])"));
  tab.params.putBool(GROUPED_KEY, true);
  tab.params.putBool(SCREEN_KEY, true);
  tab.send("ADVANCED", {SCREEN_KEY});

  tab.visible_button("SCREEN")->click();

  QPushButton *button = tab.visible_button("Tapped");
  button->click();

  REQUIRE_FALSE(tab.params.getBool(GROUPED_KEY));

  tab.flip("Screen");
  button->click();

  REQUIRE_FALSE(tab.params.getBool(GROUPED_KEY));
  REQUIRE_FALSE(tab.params.getBool(SCREEN_KEY));

  tab.flip("Screen");
  button->click();

  REQUIRE(tab.params.getBool(GROUPED_KEY));
}

TEST_CASE("FrogPilotPanel: zero text") {
  FrogPilotTab tab(QByteArray(MENU).replace(R"("unit": " s")", R"("unit": " s", "zero_text": "Never")"));
  tab.params.put(NUMBER_KEY, "0.0");
  tab.params.putBool(SWITCH_KEY, true);
  tab.send("ADVANCED", {NUMBER_KEY, SWITCH_KEY});

  tab.visible_button("DRIVING")->click();
  tab.visible_button("MANAGE")->click();

  FrogPilotNumberControl *control = tab.panel->findChild<FrogPilotNumberControl *>();

  QLabel *label = control->findChildren<QLabel *>().last();

  REQUIRE(label->text() == "Never");

  control->findChildren<QPushButton *>().last()->click();

  REQUIRE(label->text() == "0.05 s");
}

TEST_CASE("FrogPilotShareDataPage: drive") {
  StaleConnections stale_connections;
  UIFolder ui_folder;
  EnglishTranslator english_translator;
  Params params;
  params.remove("ShareFrogPilotData");

  MainWindow window;
  window.show();
  FrogPilotShareDataPage *page = window.findChild<FrogPilotShareDataPage *>();

  REQUIRE(page->isVisible());

  Drive drive;
  drive.set(true, false);

  REQUIRE_FALSE(page->isVisible());

  drive.set(false, false);
  QCoreApplication::processEvents();

  REQUIRE(page->isVisible());

  // The screen turns off 30 s after a drive, but not while the question is open
  for (int i = 0; i < 31 * UI_FREQ; ++i) {
    QMetaObject::invokeMethod(uiState(), "update");
  }

  REQUIRE(device()->isAwake());

  find_button(page, "No Thanks")->click();

  REQUIRE_FALSE(page->isVisible());
  REQUIRE(params.get("ShareFrogPilotData") == "0");

  params.remove("ShareFrogPilotData");
}

TEST_CASE("FrogPilotStats: texts") {
  const std::string rows = util::check_output(
    "python3 -c 'import json; from openpilot.frogpilot.common import frogpilot_stats; print(json.dumps(frogpilot_stats.get_rows()))'");

  QMap<QString, QJsonValue> shown_stats;
  for (const QJsonValue &row : QJsonDocument::fromJson(QByteArray::fromStdString(rows)).array()) {
    shown_stats[row["title"].toString()] = row;
  }

  const std::vector<std::tuple<QString, QString, bool, std::string, QString>> cases = {
    {"Average Speed", "value", false, "{}", "--"},
    {"Average Speed", "value", false, R"({"FrogPilotMeters": 44704, "FrogPilotSeconds": 2000})", "50 mph"},
    {"Distance Driven", "description", false, R"({"FrogPilotMeters": 40074999})", "That is 100% of the way around the Earth."},
    {"Distance Driven", "description", false, R"({"FrogPilotMeters": 40075000})", "That is 1.0 times around the Earth."},
    {"Distance Driven in Reverse", "value", false, R"({"ReverseMeters": 1609})", "5,279 foot(s)"},
    {"Distance Driven in Reverse", "value", false, R"({"ReverseMeters": 1610})", "1 mile(s)"},
    {"Distance Driven in Reverse", "value", true, R"({"ReverseMeters": 999})", "999 meter(s)"},
    {"Distance Driven in Reverse", "value", true, R"({"ReverseMeters": 1000})", "1 km"},
    {"Time With a Car Ahead", "value", false, R"({"LeadTime": 3600, "RoadTrackedTime": 7200, "TrackedTime": 36000})", "1 hour(s) (50%)"},
    {"Time With a Turn Signal On", "value", false, R"({"RoadTrackedTime": 7200, "TrackedTime": 36000, "TurnSignalTime": 3600})", "1 hour(s) (50%)"},
  };

  EnglishTranslator english_translator;
  Params params;

  for (const auto &[title, field, is_metric, stats, text] : cases) {
    params.put("FrogPilotStats", stats);
    params.putBool("IsMetric", is_metric);

    CAPTURE(stats, title.toStdString());
    REQUIRE(get_stats_rows({shown_stats[title]}).first().toObject()[field].toString() == text);
  }

  const std::vector<std::pair<std::string, bool>> newer_cases = {
    {R"({"RoadTrackedTime": 50400, "TrackedTime": 50400})", false},
    {R"({"RoadTrackedTime": 50400, "TrackedTime": 50401})", true},
  };

  for (const auto &[stats, is_newer] : newer_cases) {
    params.put("FrogPilotStats", stats);

    CAPTURE(stats);
    REQUIRE(get_stats_rows({shown_stats["Full Stops"]}).first().toObject()["description"].toString().contains("last 14 hour(s)") == is_newer);
  }

  params.remove("FrogPilotStats");
  params.remove("IsMetric");
}

TEST_CASE("SettingsWindow: back") {
  FrogPilotTab tab(MENU);
  tab.params.putBool(SWITCH_KEY, true);
  tab.send("ADVANCED", {NUMBER_KEY, SWITCH_KEY});

  int closed = 0;
  QObject::connect(tab.settings, &SettingsWindow::closeSettings, [&closed]() {
    closed++;
  });

  QPushButton *back = tab.settings->findChild<QPushButton *>();

  tab.visible_button("DRIVING")->click();
  tab.visible_button("MANAGE")->click();
  back->click();

  REQUIRE(tab.texts().contains("Switched"));

  tabs(tab.settings).last()->click();

  REQUIRE(tab.texts().contains("Section"));

  tab.visible_button("DRIVING")->click();
  tabs(tab.settings).first()->click();
  tabs(tab.settings).last()->click();

  REQUIRE(tab.texts().contains("Section"));
  REQUIRE(closed == 0);

  back->click();

  REQUIRE(closed == 1);
}

TEST_CASE("SettingsWindow: closed") {
  FrogPilotTab tab;

  tab.settings->findChild<QPushButton *>()->click();

  REQUIRE(tab.requested());
}

TEST_CASE("SoftwarePanel: automatic updates") {
  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Params params;
  params.put("GitBranch", "FrogPilot");
  params.putBool("AutomaticUpdates", true);

  SoftwarePanel panel;
  panel.show();

  flip(find_button(&panel, "Automatically Update FrogPilot")->parentWidget()->findChild<Toggle *>());

  REQUIRE_FALSE(params.getBool("AutomaticUpdates"));

  for (const char *branch : {"FrogPilot-Staging", "FrogPilot-Testing"}) {
    params.put("GitBranch", branch);
    SoftwarePanel test_panel;

    REQUIRE(find_button(&test_panel, "Automatically Update FrogPilot") == nullptr);
  }

  params.remove("AutomaticUpdates");
  params.remove("GitBranch");
}

TEST_CASE("SoftwarePanel: device ID") {
  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Params params;
  params.remove("FrogPilotDongleId");

  SoftwarePanel panel;
  panel.show();

  QWidget *row = find_button(&panel, "FrogPilot Device ID")->parentWidget();

  REQUIRE_FALSE(row->isVisible());

  params.put("FrogPilotDongleId", "0123456789abcdef");
  panel.hide();
  panel.show();

  REQUIRE(row->isVisible());
  REQUIRE(row->findChildren<QLabel *>().last()->text() == "0123 4567 89ab cdef");

  params.remove("FrogPilotDongleId");
}

TEST_CASE("SoftwarePanel: error log") {
  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Dialogs dialogs;

  QDir().mkpath(QString::fromStdString(Path::comma_home()));
  QFile file(QString::fromStdString(Path::comma_home() + "/error_log.json"));
  file.remove();

  SoftwarePanel panel;
  dialogs.answer(true);
  find_button(&panel, "VIEW")->click();

  REQUIRE(dialogs.shown.takeFirst() == "There are no errors to show.");

  QJsonArray errors;
  for (const auto &[process, seconds] : {std::pair("plannerd", 300), std::pair("radard", 7200)}) {
    errors.append(QJsonObject{
      {"build", "0.9.7 / 0123ab / FrogPilot"},
      {"calls", QJsonArray{"vector<int> (a.cc:7)", "<module> (plannerd.py:41)"}},
      {"message", "ValueError: No <answer>\nfor <b>"},
      {"process", process},
      {"timestamp", QDateTime::currentSecsSinceEpoch() - seconds},
    });
  }

  file.open(QIODevice::WriteOnly);
  file.write(QJsonDocument(errors).toJson());
  file.close();

  dialogs.shown.clear();
  dialogs.answer(true);
  find_button(&panel, "VIEW")->click();

  QTextDocument text;
  text.setHtml(dialogs.shown.takeFirst());

  QStringList lines = {"0.9.7 / 0123ab / FrogPilot", "ValueError: No <answer> for <b>", "vector<int> (a.cc:7)", "<module> (plannerd.py:41)"};

  REQUIRE(text.toPlainText().split("\n") == QStringList{"plannerd, 5 minute(s) ago"} + lines + QStringList{"", "radard, 2 hour(s) ago"} + lines);

  file.remove();
}

TEST_CASE("SoftwarePanel: keep settings") {
  auto [keeps, closes, engages] = GENERATE(table<bool, bool, bool>({{false, false, false}, {false, false, true}, {false, true, false}, {true, false, false}}));

  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Dialogs dialogs;
  Params params;
  params.remove("DoUninstall");
  params.remove("EraseSettingsCopy");

  SoftwarePanel panel;
  panel.show();
  Drive drive;
  drive.set(true, false);

  dialogs.before_last_answer = [&drive, &panel, close = closes, engage = engages]() {
    drive.set(true, engage);
    panel.setVisible(!close);
  };
  dialogs.answer(true);
  dialogs.answer(keeps);
  find_button(&panel, "UNINSTALL")->click();

  CAPTURE(keeps, closes, engages);
  REQUIRE(params.getBool("DoUninstall") == !(closes || engages));
  REQUIRE(params.getBool("EraseSettingsCopy") == !(closes || engages || keeps));
}

TEST_CASE("SoftwarePanel: no branches") {
  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Dialogs dialogs;

  SoftwarePanel panel;
  dialogs.answer(false);
  find_button(&panel, "SELECT")->click();

  REQUIRE_FALSE(dialogs.shown.filter("Failed to get available branches").isEmpty());
}

TEST_CASE("SoftwarePanel: share data") {
  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Params params;
  params.putBool("ShareFrogPilotData", true);

  SoftwarePanel panel;
  panel.show();

  flip(find_button(&panel, "Help Improve FrogPilot")->parentWidget()->findChild<Toggle *>());

  REQUIRE_FALSE(params.getBool("ShareFrogPilotData"));

  params.remove("ShareFrogPilotData");
}

TEST_CASE("SoftwarePanel: target branch") {
  const bool tested = GENERATE(false, true);

  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Dialogs dialogs;
  Params params;
  params.put("UpdaterAvailableBranches", "3x-text-size,FrogPilot,FrogPilot-Development-1.0,FrogPilot-Testing,FrogPilot-Vetting");
  params.putBool("IsTestedBranch", tested);

  SoftwarePanel panel;
  dialogs.answer(false);
  find_button(&panel, "SELECT")->click();

  for (const char *branch : {"FrogPilot", "FrogPilot-Testing"}) {
    REQUIRE(dialogs.shown.contains(branch));
  }

  for (const char *branch : {"3x-text-size", "FrogPilot-Development-1.0", "FrogPilot-Vetting"}) {
    REQUIRE(dialogs.shown.contains(branch) == !tested);
  }

  params.remove("IsTestedBranch");
  params.remove("UpdaterAvailableBranches");
}

TEST_CASE("SoftwarePanel: uninstall") {
  auto [engaged, engages] = GENERATE(table<bool, bool>({{false, false}, {false, true}, {true, true}}));

  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Dialogs dialogs;
  Params params;
  params.remove("DoUninstall");

  SoftwarePanel panel;
  panel.show();
  Drive drive;
  drive.set(true, engaged);

  QTimer::singleShot(0, [&drive, next = engages]() {
    drive.set(true, next);
  });
  dialogs.answer(true);
  dialogs.answer(true);
  find_button(&panel, "UNINSTALL")->click();

  CAPTURE(engaged, engages);
  REQUIRE(dialogs.shown.contains("Disengage to Uninstall") == engaged);
  REQUIRE(params.getBool("DoUninstall") == !engages);
}

TEST_CASE("TogglesPanel: alpha longitudinal on a release branch") {
  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Params params;
  params.putBool("IsReleaseBranch", true);

  MessageBuilder msg;
  msg.initRoot<cereal::CarParams>().setExperimentalLongitudinalAvailable(true);
  store("CarParamsPersistent", msg);

  TogglesPanel panel(nullptr);
  QShowEvent event;
  panel.showEvent(&event);

  params.remove("CarParamsPersistent");
  params.remove("IsReleaseBranch");

  REQUIRE_FALSE(find_button(&panel, "openpilot Longitudinal Control (Alpha)")->parentWidget()->isHidden());
}

TEST_CASE("TogglesPanel: restart for a changed setting") {
  const QString title = GENERATE("Disengage on Accelerator Pedal", "Enable openpilot", "Record and Upload Driver Camera");

  StaleConnections stale_connections;
  EnglishTranslator english_translator;
  Params params;
  params.remove("OnroadCycleRequested");

  TogglesPanel panel(nullptr);
  Toggle *toggle = find_button(&panel, title)->parentWidget()->findChild<Toggle *>();

  Drive drive;
  drive.set(true, true);
  bool usable_while_engaged = toggle->getEnabled();
  drive.set(true, false);

  CAPTURE(title.toStdString());
  REQUIRE_FALSE(usable_while_engaged);
  REQUIRE(toggle->getEnabled());

  emit toggle->stateChanged(true);

  REQUIRE(params.getBool("OnroadCycleRequested"));
}
