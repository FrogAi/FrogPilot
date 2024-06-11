#include "catch2/catch.hpp"

#include <set>

#include <QCoreApplication>
#include <QDataStream>
#include <QDir>
#include <QJsonDocument>
#include <QMouseEvent>
#include <QTemporaryDir>

#include "selfdrive/ui/qt/onroad/onroad_home.h"
#include "selfdrive/ui/qt/sidebar.h"

using Pixels = std::map<std::pair<int, int>, char>;

const std::map<char, QColor> LETTER_COLORS = {
  {'.', QColor(255, 255, 255, 0)},
  {'B', QColor(0, 0, 255)},
  {'G', QColor(0, 255, 0)},
  {'R', QColor(255, 0, 0)},
};
const std::map<QString, QColor> THEME_COLORS = {
  {"LaneLines", QColor(10, 20, 30, 200)},
  {"LeadMarker", QColor(40, 50, 60, 200)},
  {"Path", QColor(70, 80, 90, 200)},
  {"Sidebar1", QColor(100, 110, 120, 200)},
  {"Sidebar2", QColor(130, 140, 150, 200)},
  {"Sidebar3", QColor(160, 170, 180, 200)},
};

const QColor SIDEBAR_GRAY(57, 57, 57);

const QSize ROAD_VIEW(80, 240);

struct ThemePicture {
  int milliseconds, x, y;

  std::vector<std::string> rows;
};

template <typename... Values>
QByteArray pack(Values... values) {
  QByteArray packed;
  QDataStream stream(&packed, QIODevice::WriteOnly);
  (stream << ... << values);

  return packed;
}

QByteArray new_chunk(const QByteArray &kind, const QByteArray &data) {
  return pack(data.size()) + kind + data + "sum?";
}

QByteArray pack_rows(const std::vector<std::string> &rows) {
  QByteArray bytes;
  for (const std::string &row : rows) {
    bytes += '\0';

    for (char letter : row) {
      bytes += static_cast<char>(std::distance(LETTER_COLORS.begin(), LETTER_COLORS.find(letter)));
    }
  }

  return qCompress(bytes).mid(4);
}

QColor over_black(const QColor &color) {
  return QColor::fromRgbF(color.redF() * color.alphaF(), color.greenF() * color.alphaF(), color.blueF() * color.alphaF());
}

QColor opaque(const QString &name) {
  return QColor(THEME_COLORS.at(name).rgb());
}

template <typename Draw>
QImage drawn(const QSize &size, const QColor &background, Draw draw) {
  QImage image(size, QImage::Format_ARGB32_Premultiplied);
  image.fill(background);

  QPainter p(&image);
  draw(p);

  return image;
}

Pixels read_letters(const QImage &image) {
  Pixels pixels;
  for (int y = 0; y < image.height(); y++) {
    for (int x = 0; x < image.width(); x++) {
      for (const auto &[letter, color] : LETTER_COLORS) {
        if (letter != '.' && image.pixelColor(x, y) == color) {
          pixels[{x, y}] = letter;
        }
      }
    }
  }

  return pixels;
}

void require_color(const QColor &color, const QColor &expected) {
  CAPTURE(color.name().toStdString(), expected.name().toStdString());
  REQUIRE(std::abs(color.blue() - expected.blue()) <= 2);
  REQUIRE(std::abs(color.green() - expected.green()) <= 2);
  REQUIRE(std::abs(color.red() - expected.red()) <= 2);
}

void write_file(const QString &path, const QByteArray &data) {
  QDir().mkpath(QFileInfo(path).path());

  QFile file(path);
  file.open(QIODevice::WriteOnly);
  file.write(data);
}

void write_picture(const QString &path, const std::vector<std::string> &still, const std::vector<ThemePicture> &pictures = {}, int plays = 0) {
  const int height = still.size();
  const int width = still[0].size();

  QByteArray alphas, colors;
  for (const auto &[letter, color] : LETTER_COLORS) {
    alphas += static_cast<char>(color.alpha());
    colors += pack(static_cast<quint8>(color.red()), static_cast<quint8>(color.green()), static_cast<quint8>(color.blue()));
  }

  QByteArray chunks = new_chunk("IHDR", pack(width, height) + QByteArray("\x08\x03\x00\x00\x00", 5));

  if (!pictures.empty()) {
    chunks += new_chunk("acTL", pack(static_cast<int>(pictures.size()), plays));
  }

  chunks += new_chunk("PLTE", colors) + new_chunk("tRNS", alphas) + new_chunk("IDAT", pack_rows(still));

  for (const ThemePicture &picture : pictures) {
    const int picture_height = picture.rows.size();
    const int picture_width = picture.rows[0].size();

    chunks += new_chunk("fcTL", pack(0, picture_width, picture_height, picture.x, picture.y, static_cast<quint16>(picture.milliseconds),
                                     static_cast<quint16>(1000)));
    chunks += new_chunk("fdAT", pack(0) + pack_rows(picture.rows));
  }

  write_file(path, "\x89PNG\r\n\x1a\n" + chunks + new_chunk("IEND", ""));
}

struct RoadWidget : AnnotatedCameraWidget {
  RoadWidget() : AnnotatedCameraWidget(VISION_STREAM_ROAD) {
    resize(100, 100);
  }

  using AnnotatedCameraWidget::drawLaneLines;
  using AnnotatedCameraWidget::drawLead;
  using AnnotatedCameraWidget::showEvent;
};

// Only the newest state's requests go out, so the one every test shares takes over this one's sender
struct SeparateState : UIState {
  SeparateState() {
    std::swap(fppm, uiState()->fppm);
  }
};

struct SmallAlert : OnroadAlerts {
  SmallAlert() {
    alert.size = cereal::ControlsState::AlertSize::SMALL;

    resize(200, 300);
  }

  // From the bottom of the road to the top of the alert
  int getHeight() {
    QImage image(size(), QImage::Format_RGB32);
    image.fill(Qt::black);
    render(&image, QPoint(), QRegion(), QWidget::RenderFlags());

    int top = 0;
    while (image.pixelColor(width() / 2, top) == QColor(Qt::black)) {
      top++;
    }

    return height() - top;
  }
};

// A theme of small pictures where the UI looks for the shipped one, and the setting that turns it on
struct SmallTheme {
  SmallTheme() {
    QDir folder(temp.path());
    folder.mkpath("selfdrive/ui");

    QFile::link(QCoreApplication::applicationDirPath() + "/../../assets", folder.filePath("selfdrive/assets"));
    QDir::setCurrent(folder.filePath("selfdrive/ui"));

    QJsonObject colors;
    for (const auto &[name, color] : THEME_COLORS) {
      colors[name] = QJsonObject{{"alpha", color.alpha()}, {"blue", color.blue()}, {"green", color.green()}, {"red", color.red()}};
    }

    write_file(THEME_DIR + "colors/colors.json", QJsonDocument(colors).toJson());

    write_picture(THEME_DIR + "icons/button_bookmarked.png", {".."}, {{300, 0, 0, {"R"}}, {300, 0, 0, {"RR"}}}, 1);
    write_picture(THEME_DIR + "icons/button_flag.png", {"."}, {{300, 0, 0, {"G"}}});
    write_picture(THEME_DIR + "icons/button_home.png", {"."}, {{300, 0, 0, {"B"}}});
    write_picture(THEME_DIR + "icons/button_settings.png", {"GR"});
    write_picture(THEME_DIR + "signals/turn_signal.png", {std::string(100, 'R')}, {{200, 0, 0, {std::string(100, 'R')}}});
    write_picture(THEME_DIR + "signals/turn_signal_blindspot.png", {".."}, {{50, 0, 0, {"BG"}}, {50, 0, 0, {"GB"}}});

    // A new publisher drops the readers an earlier test left, and they only come back when they next read
    QMetaObject::invokeMethod(uiState(), "update");
  }

  ~SmallTheme() {
    turn(false);

    QDir::setCurrent(cwd);
  }

  void turn(bool on) {
    MessageBuilder msg;
    msg.initEvent().initFrogpilotToggles().setToggles(QJsonDocument(QJsonObject{{"custom_themes", on}}).toJson().toStdString());
    pm.send("frogpilotToggles", msg);

    QMetaObject::invokeMethod(uiState(), "update");
  }

  QString cwd = QDir::currentPath();

  QTemporaryDir temp;

  PubMaster pm{{"frogpilotToggles"}};
};

struct ThemedSidebar {
  ThemedSidebar() {
    sidebar.show();

    // An earlier test can leave the screen off
    device()->resetInteractiveTimeout();

    theme.turn(true);
  }

  // The bottom button's first two pixels
  std::vector<QColor> button(int frames = 1) {
    for (int i = 0; i < frames; i++) {
      uiState()->sm->frame++;
      sidebar.updateState(*uiState());
    }

    const QImage &canvas = sidebar.findChild<FrogPilotHomeButton *>()->canvas;

    return {canvas.pixelColor(0, 0), canvas.pixelColor(1, 0)};
  }

  void tap() {
    FrogPilotHomeButton *home_button = sidebar.findChild<FrogPilotHomeButton *>();

    for (QEvent::Type type : {QEvent::MouseButtonPress, QEvent::MouseButtonRelease}) {
      QMouseEvent event(type, home_button->rect().center(), Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
      QCoreApplication::sendEvent(home_button, &event);
    }
  }

  SmallTheme theme;

  Sidebar sidebar;
};

// The road view while a car signals, one frame at a time
struct TurnSignals {
  TurnSignals() {
    s.theme = std::make_unique<FrogPilotTheme>();
  }

  Pixels draw() {
    image = drawn(road_view, Qt::transparent, [this](QPainter &p) {
      shown = renderer.draw(p, s, road_view, has_map_button);
    });

    return read_letters(image);
  }

  Pixels draw(bool left, bool right, bool left_blindspot = false, bool right_blindspot = false) {
    cereal::CarState::Builder car_state = car_state_msg.initEvent().initCarState();
    car_state.setLeftBlinker(left);
    car_state.setLeftBlindspot(left_blindspot);
    car_state.setRightBlinker(right);
    car_state.setRightBlindspot(right_blindspot);

    s.sm->update_msgs(0, {{"carState", car_state_msg.getRoot<cereal::Event>().asReader()}});

    return draw();
  }

  bool has_map_button = false;
  bool shown = false;

  FrogPilotTurnSignalRenderer renderer;

  MessageBuilder car_state_msg;

  QImage image;

  QSize road_view = ROAD_VIEW;

  SeparateState s;
};

TEST_CASE("AnnotatedCameraWidget: shown again") {
  SmallTheme theme;
  TurnSignals turn_signals;
  turn_signals.draw(true, false);

  RoadWidget widget;

  auto draw = [&]() {
    return read_letters(drawn(ROAD_VIEW, Qt::transparent, [&](QPainter &p) {
      widget.turn_signal_renderer.draw(p, turn_signals.s, ROAD_VIEW, false);
    }));
  };

  const Pixels first = draw();

  REQUIRE(draw() != first);

  widget.showEvent(nullptr);

  REQUIRE(draw() == first);
}

TEST_CASE("AnnotatedCameraWidget: theme colors") {
  SmallTheme theme;
  RoadWidget widget;

  UIState *s = uiState();
  UIScene scene = s->scene;

  PubMaster pm({"controlsState"});
  QMetaObject::invokeMethod(s, "update");

  MessageBuilder controls_state_msg;
  controls_state_msg.initEvent().initControlsState();
  pm.send("controlsState", controls_state_msg);

  MessageBuilder lead_msg;
  const cereal::RadarState::LeadData::Reader lead = lead_msg.initRoot<cereal::RadarState::LeadData>().asReader();

  for (bool themed : {false, true}) {
    theme.turn(themed);

    s->scene.lane_line_probs[0] = 0.5;
    s->scene.lane_line_vertices[0] = QPolygonF(QRectF(0, 0, 20, 100));
    s->scene.track_vertices = QPolygonF(QRectF(40, 0, 20, 100));

    const QImage road = drawn(widget.size(), Qt::black, [&](QPainter &p) {
      p.setPen(Qt::NoPen);
      widget.drawLaneLines(p, s);
    });
    const QImage marker = drawn(widget.size(), Qt::black, [&](QPainter &p) {
      p.setPen(Qt::NoPen);
      widget.drawLead(p, lead, QPointF(50, 20));
    });

    QColor lane_line(255, 255, 255), lead_marker(201, 34, 49), path = QColor::fromHslF(148 / 360., 0.94, 0.51, 0.4);
    if (themed) {
      lane_line = THEME_COLORS.at("LaneLines");
      lead_marker = opaque("LeadMarker");
      path = THEME_COLORS.at("Path");
    }

    lane_line.setAlphaF(0.5);

    CAPTURE(themed);
    require_color(marker.pixelColor(50, 17), QColor(218, 202, 37));
    require_color(marker.pixelColor(50, 60), lead_marker);
    require_color(road.pixelColor(10, 50), over_black(lane_line));
    require_color(road.pixelColor(50, 99), over_black(path));

    if (themed) {
      path.setAlphaF(0.5);
      require_color(road.pixelColor(50, 50), over_black(path));

      path.setAlphaF(0.1);
      require_color(road.pixelColor(50, 0), over_black(path));
    }
  }

  s->scene = scene;
}

TEST_CASE("AnnotatedCameraWidget: theme path acceleration") {
  SmallTheme theme;
  RoadWidget widget;

  UIState *s = uiState();
  UIScene scene = s->scene;

  PubMaster pm({"controlsState", "uiPlan"});
  QMetaObject::invokeMethod(s, "update");

  MessageBuilder controls_state_msg;
  controls_state_msg.initEvent().initControlsState().setExperimentalMode(true);
  pm.send("controlsState", controls_state_msg);

  for (const auto &[acceleration, stock_share] : std::vector<std::pair<float, float>>{{-1.0, 1.0}, {0.0, 0.0}, {0.25, 0.375}, {1.0, 1.0}}) {
    float accelerations[] = {acceleration, acceleration};
    MessageBuilder ui_plan_msg;
    ui_plan_msg.initEvent().initUiPlan().setAccel(accelerations);
    pm.send("uiPlan", ui_plan_msg);

    std::vector<QColor> colors;
    for (bool themed : {false, true}) {
      theme.turn(themed);

      // The right side comes first, from far to near, then the left side from near to far
      s->scene.track_vertices = QVector<QPointF>{QPointF(60, 10), QPointF(60, 90), QPointF(40, 90), QPointF(40, 10)};

      colors.push_back(drawn(widget.size(), Qt::black, [&](QPainter &p) {
        widget.drawLaneLines(p, s);
      }).pixelColor(50, 89));
    }

    QColor path = THEME_COLORS.at("Path");
    path.setAlphaF(0.4);
    path = over_black(path);

    CAPTURE(acceleration);
    require_color(colors[1], QColor(path.red() + (colors[0].red() - path.red()) * stock_share, path.green() + (colors[0].green() - path.green()) * stock_share,
                                    path.blue() + (colors[0].blue() - path.blue()) * stock_share));
  }

  s->scene = scene;
}

TEST_CASE("FrogPilotAnimation: animation") {
  QTemporaryDir temp;
  write_picture(temp.filePath("animation.png"), {"BBBB", "BBBB", "BBBB"}, {{50, 1, 0, {"RG"}}, {100, 0, 1, {"BR", ".G"}}}, 3);

  FrogPilotAnimation animation(temp.filePath("animation.png"));

  REQUIRE(animation.plays == 3);

  const Pixels first = {{{11, 20}, 'R'}, {{12, 20}, 'G'}};
  const Pixels second = {{{10, 21}, 'B'}, {{11, 21}, 'R'}, {{11, 22}, 'G'}};
  const std::vector<Pixels> expected = {first, second, second, first};

  for (int frame = 0; frame < expected.size(); frame++) {
    Pixels mirrored;
    for (const auto &[position, letter] : expected[frame]) {
      mirrored[{23 - position.first, position.second}] = letter;
    }

    for (const auto &[right, pixels] : std::map<bool, Pixels>{{false, expected[frame]}, {true, mirrored}}) {
      QImage image(30, 30, QImage::Format_ARGB32_Premultiplied);
      image.fill(Qt::transparent);

      QPainter p(&image);
      animation.draw(p, frame, 10, 20, right);
      p.end();

      CAPTURE(frame, right);
      REQUIRE(read_letters(image) == pixels);
    }
  }
}

TEST_CASE("FrogPilotAnimation: still") {
  QTemporaryDir temp;
  write_picture(temp.filePath("still.png"), {"R.", "GB"});

  FrogPilotAnimation still(temp.filePath("still.png"));

  const QImage image = drawn(QSize(30, 30), Qt::transparent, [&](QPainter &p) {
    still.draw(p, 7, 10, 20);
  });

  REQUIRE(read_letters(image) == Pixels{{{10, 20}, 'R'}, {{10, 21}, 'G'}, {{11, 21}, 'B'}});
}

TEST_CASE("FrogPilotTurnSignalRenderer: alerts") {
  const cereal::ControlsState::AlertSize NONE = cereal::ControlsState::AlertSize::NONE;
  const cereal::ControlsState::AlertSize SMALL = cereal::ControlsState::AlertSize::SMALL;

  SmallTheme theme;
  TurnSignals turn_signals;

  const int alert_height = SmallAlert().getHeight();

  const std::vector<std::pair<cereal::ControlsState::AlertSize, std::vector<std::pair<cereal::ControlsState::AlertSize, double>>>> cases = {
    {NONE, {{NONE, 0}, {SMALL, 0.2}, {SMALL, 0.4}, {SMALL, 0.6}, {SMALL, 0.8}, {SMALL, 1}, {SMALL, 1}, {NONE, 0.8}, {NONE, 0.6}, {NONE, 0.4}, {NONE, 0.2},
            {NONE, 0}, {NONE, 0}}},
    {SMALL, {{SMALL, 1}}},
  };

  for (const auto &[start_alert, steps] : cases) {
    turn_signals.renderer = FrogPilotTurnSignalRenderer();
    turn_signals.renderer.alert_size = start_alert;
    turn_signals.draw(true, false);

    for (const auto &[alert, lifted] : steps) {
      turn_signals.renderer.alert_size = alert;

      std::set<int> rows;
      for (const auto &[position, letter] : turn_signals.draw(true, false)) {
        rows.insert(position.second);
      }

      CAPTURE(lifted);
      REQUIRE(rows == std::set<int>{ROAD_VIEW.height() - 1 - static_cast<int>(std::nearbyint(alert_height * lifted))});
      REQUIRE(turn_signals.shown);
    }
  }

  for (cereal::ControlsState::AlertSize alert : {cereal::ControlsState::AlertSize::MID, cereal::ControlsState::AlertSize::FULL}) {
    turn_signals.renderer.alert_size = alert;

    REQUIRE(turn_signals.draw(true, false).empty());
    REQUIRE_FALSE(turn_signals.shown);
  }
}

TEST_CASE("FrogPilotTurnSignalRenderer: blindspot") {
  SmallTheme theme;

  for (bool left : {false, true}) {
    TurnSignals turn_signals;

    for (const auto &[same_side, other_side, expected] : std::vector<std::tuple<bool, bool, std::string>>{
           {false, false, ""}, {false, false, std::string(25, 'R')}, {true, false, "BG"}, {true, false, "GB"}, {false, false, ""},
           {false, false, std::string(25, 'R')}, {false, true, std::string(50, 'R')}}) {
      Pixels shown;
      if (left) {
        shown = turn_signals.draw(true, false, same_side, other_side);
      } else {
        shown = turn_signals.draw(false, true, other_side, same_side);
      }

      Pixels pixels;
      for (int i = 0; i < expected.size(); i++) {
        if (left) {
          pixels[{ROAD_VIEW.width() - expected.size() + i, ROAD_VIEW.height() - 1}] = expected[i];
        } else {
          pixels[{expected.size() - 1 - i, ROAD_VIEW.height() - 1}] = expected[i];
        }
      }

      CAPTURE(expected, left);
      REQUIRE(shown == pixels);
    }
  }
}

TEST_CASE("FrogPilotTurnSignalRenderer: crossing") {
  const std::string narrow = "R" + std::string(18, '.') + "B";
  const std::string wide = "R" + std::string(98, '.') + "B";

  SmallTheme theme;

  for (const auto &[still, milliseconds, positions] : std::vector<std::tuple<std::string, int, std::map<int, std::map<int, char>>>>{
         {narrow, 200, {{0, {}}, {1, {{55, 'R'}, {74, 'B'}}}, {3, {{5, 'R'}, {24, 'B'}}}, {4, {}}, {5, {{55, 'R'}, {74, 'B'}}}}},
         {wide, 0, {{0, {}}, {10, {{35, 'R'}}}, {30, {{44, 'B'}}}, {40, {}}, {50, {{35, 'R'}}}}},
         {wide, 200, {{0, {}}, {1, {{55, 'R'}}}, {3, {{5, 'R'}}}, {4, {{79, 'B'}}}, {5, {{54, 'B'}, {55, 'R'}}}}}}) {
    std::vector<ThemePicture> pictures;
    if (milliseconds > 0) {
      pictures.push_back({milliseconds, 0, 0, {still}});
    }

    write_picture(THEME_DIR + "signals/turn_signal.png", {still}, pictures);

    for (bool left : {false, true}) {
      TurnSignals turn_signals;

      for (int frame = 0; frame <= positions.rbegin()->first; frame++) {
        std::map<int, char> shown;
        for (const auto &[position, letter] : turn_signals.draw(left, !left)) {
          if (left) {
            shown[position.first] = letter;
          } else {
            shown[ROAD_VIEW.width() - 1 - position.first] = letter;
          }
        }

        if (positions.count(frame) > 0) {
          CAPTURE(frame, left, milliseconds, still);
          REQUIRE(shown == positions.at(frame));
        }
      }
    }
  }
}

TEST_CASE("FrogPilotTurnSignalRenderer: map button") {
  const cereal::ControlsState::AlertSize NONE = cereal::ControlsState::AlertSize::NONE;
  const cereal::ControlsState::AlertSize SMALL = cereal::ControlsState::AlertSize::SMALL;

  SmallTheme theme;

  RoadWidget widget;
  widget.resize(500, 500);
  widget.map_settings_btn->setEnabled(true);

  for (bool right_hand_drive : {false, true}) {
    MessageBuilder monitoring_msg;
    monitoring_msg.initEvent().initDriverMonitoringState().setIsRHD(right_hand_drive);

    TurnSignals turn_signals;
    turn_signals.has_map_button = true;
    turn_signals.road_view = widget.size();
    turn_signals.s.sm->update_msgs(0, {{"driverMonitoringState", monitoring_msg.getRoot<cereal::Event>().asReader()}});

    widget.updateState(turn_signals.s);
    widget.layout()->activate();

    const QRect button = widget.map_settings_btn->geometry();

    const std::set<int> left_edge = {0, 1};
    const std::set<int> right_edge = {498, 499};

    std::set<int> left_signal = right_edge;
    std::set<int> right_signal = left_edge;
    if (right_hand_drive) {
      right_signal = {button.right() + 1, button.right() + 2};
    } else {
      left_signal = {button.left() - 2, button.left() - 1};
    }

    for (const auto &[left, alert_size, expected] : std::vector<std::tuple<bool, cereal::ControlsState::AlertSize, std::set<int>>>{
           {false, NONE, right_signal}, {false, SMALL, left_edge}, {true, NONE, left_signal}, {true, SMALL, right_edge}}) {
      turn_signals.renderer = FrogPilotTurnSignalRenderer();
      turn_signals.renderer.alert_size = alert_size;

      std::set<int> columns;
      for (const auto &[position, letter] : turn_signals.draw(left, !left, true, true)) {
        columns.insert(position.first);
      }

      CAPTURE(alert_size, left, right_hand_drive);
      REQUIRE(columns == expected);
    }
  }
}

TEST_CASE("FrogPilotTurnSignalRenderer: new drive") {
  SmallTheme theme;
  TurnSignals turn_signals;
  turn_signals.draw(true, false);

  // The last carState is from the drive before
  turn_signals.s.scene.started_frame = turn_signals.s.sm->frame;

  for (int i = 0; i < 2; i++) {
    REQUIRE(turn_signals.draw().empty());
    REQUIRE_FALSE(turn_signals.shown);
  }
}

TEST_CASE("FrogPilotTurnSignalRenderer: no signal") {
  SmallTheme theme;
  TurnSignals turn_signals;

  for (const auto &[left, right, expected] : std::vector<std::tuple<bool, bool, int>>{
         {true, false, 0}, {true, false, 25}, {false, false, 0}, {true, false, 0}, {true, false, 25}, {true, true, 0}}) {
    REQUIRE(turn_signals.draw(left, right).size() == expected);
    REQUIRE(turn_signals.shown == (left != right));
  }
}

TEST_CASE("FrogPilotTurnSignalRenderer: shipped theme") {
  const QString cwd = QDir::currentPath();
  QDir::setCurrent(QCoreApplication::applicationDirPath() + "/..");

  for (bool left : {false, true}) {
    TurnSignals turn_signals;

    const FrogPilotAnimation &crossing = turn_signals.s.theme->turn_signal;
    turn_signals.road_view.setHeight(crossing.height);

    int frame = -1;
    std::set<int> distances;
    while (distances.empty() && frame < UI_FREQ) {
      turn_signals.draw(left, !left);
      frame++;

      for (int y = 0; y < turn_signals.image.height(); y++) {
        for (int x = 0; x < turn_signals.image.width(); x++) {
          if (turn_signals.image.pixelColor(x, y).alpha() == 0) {
            continue;
          }

          if (left) {
            distances.insert(turn_signals.image.width() - 1 - x);
          } else {
            distances.insert(x);
          }
        }
      }
    }

    CAPTURE(frame, left);
    REQUIRE(frame > 0);
    REQUIRE(frame <= 0.2 * UI_FREQ);
    REQUIRE(*distances.begin() == 0);
    REQUIRE(*distances.rbegin() < crossing.width / crossing.play_frames);
  }

  QDir::setCurrent(cwd);
}

TEST_CASE("OnroadWindow: alert size") {
  SeparateState s;
  s.scene.started = true;
  s.status = STATUS_DISENGAGED;

  OnroadWindow window;

  MessageBuilder controls_state_msg;
  cereal::ControlsState::Builder controls_state = controls_state_msg.initEvent().initControlsState();
  controls_state.setAlertSize(cereal::ControlsState::AlertSize::SMALL);
  controls_state.setAlertType("alert");

  s.sm->update_msgs(0, {{"controlsState", controls_state_msg.getRoot<cereal::Event>().asReader()}});

  QMetaObject::invokeMethod(&window, "updateState", Q_ARG(UIState, s));

  REQUIRE(window.findChild<AnnotatedCameraWidget *>()->turn_signal_renderer.alert_size == cereal::ControlsState::AlertSize::SMALL);
}

TEST_CASE("Sidebar: boxes") {
  const QColor red(201, 34, 49), white(255, 255, 255), yellow(218, 202, 37);

  ThemedSidebar themed;

  for (const auto &[good, on, expected] : std::vector<std::tuple<bool, bool, std::vector<QColor>>>{
         {true, true, {opaque("Sidebar1"), opaque("Sidebar2"), opaque("Sidebar3")}}, {true, false, {white, white, white}}, {false, true, {red, red, yellow}}}) {
    themed.theme.turn(on);

    SeparateState s;

    MessageBuilder device_state_msg;
    cereal::DeviceState::Builder device_state = device_state_msg.initEvent().initDeviceState();
    if (good) {
      device_state.setLastAthenaPingTime(nanos_since_boot());
      device_state.setThermalStatus(cereal::DeviceState::ThermalStatus::GREEN);
      s.scene.pandaType = cereal::PandaState::PandaType::TRES;
    } else {
      device_state.setThermalStatus(cereal::DeviceState::ThermalStatus::RED);
      s.scene.pandaType = cereal::PandaState::PandaType::UNKNOWN;
    }

    s.sm->update_msgs(0, {{"deviceState", device_state_msg.getRoot<cereal::Event>().asReader()}});
    themed.sidebar.updateState(s);

    std::vector<QColor> colors;
    for (const char *name : {"tempStatus", "pandaStatus", "connectStatus"}) {
      colors.push_back(themed.sidebar.property(name).value<ItemStatus>().second);
    }

    CAPTURE(good, on);
    REQUIRE(colors == expected);
  }
}

TEST_CASE("Sidebar: fade") {
  ThemedSidebar themed;
  themed.sidebar.offroadTransition(false);

  for (const QColor &expected : {QColor(0, 63, 191), QColor(0, 127, 127), QColor(0, 191, 63), QColor(0, 255, 0)}) {
    require_color(themed.button()[0], expected);
  }

  themed.tap();

  require_color(themed.button()[0], QColor(63, 191, 0));

  // The sidebar opens again after the drive
  uiState()->sm->frame += 100;
  themed.sidebar.offroadTransition(true);

  require_color(themed.button()[0], QColor(47, 143, 63));
}

TEST_CASE("Sidebar: setting off") {
  ThemedSidebar themed;

  for (bool on : {true, false}) {
    themed.theme.turn(on);

    QImage image(themed.sidebar.size(), QImage::Format_RGB32);
    themed.sidebar.render(&image, QPoint(), QRegion(), QWidget::RenderFlags());

    REQUIRE((themed.sidebar.findChild<FrogPilotHomeButton *>() != nullptr) == on);
    REQUIRE((image.pixelColor(149, 93) == LETTER_COLORS.at('G') && image.pixelColor(150, 93) == LETTER_COLORS.at('R')) == on);
  }
}

TEST_CASE("Sidebar: tap") {
  const QColor green = LETTER_COLORS.at('G');
  const QColor red = LETTER_COLORS.at('R');

  ThemedSidebar themed;
  themed.sidebar.offroadTransition(false);
  themed.button();

  SubMaster sm({"userFlag"});

  for (int i = 0; i < 2; i++) {
    themed.tap();
    sm.update(0);

    REQUIRE(sm.updated("userFlag"));
    REQUIRE(themed.button(6) == std::vector<QColor>{red, SIDEBAR_GRAY});
    REQUIRE(themed.button() == std::vector<QColor>{red, red});
  }

  REQUIRE(themed.button(5) == std::vector<QColor>{red, red});
  REQUIRE(themed.button(4) == std::vector<QColor>{green, SIDEBAR_GRAY});
}
