#include "catch2/catch.hpp"

#include <QPainter>

#include "selfdrive/ui/qt/onroad/annotated_camera.h"

#include "frogpilot/selfdrive/ui/tests/english_translator.h"

class DrawingWidget : public AnnotatedCameraWidget {
public:
  using AnnotatedCameraWidget::AnnotatedCameraWidget;
  using AnnotatedCameraWidget::drawHud;
  using AnnotatedCameraWidget::drawLaneLines;
};

class RecordingTranslator : public EnglishTranslator {
public:
  QString translate(const char *context, const char *source_text, const char *disambiguation = nullptr, int n = -1) const override {
    texts << source_text;

    return source_text;
  }

  mutable QStringList texts;
};

TEST_CASE("AnnotatedCameraWidget: path colors") {
  PubMaster pm({"controlsState", "uiPlan"});

  UIState *s = uiState();

  // A new publisher drops the readers an earlier test left, and they only come back when they next read
  QMetaObject::invokeMethod(s, "update");

  MessageBuilder controls_state_msg;
  controls_state_msg.initEvent().initControlsState().setExperimentalMode(true);
  pm.send("controlsState", controls_state_msg);

  float speeding_up_then_slowing[] = {2.0, -2.0};
  MessageBuilder ui_plan_msg;
  ui_plan_msg.initEvent().initUiPlan().setAccel(speeding_up_then_slowing);
  pm.send("uiPlan", ui_plan_msg);

  QMetaObject::invokeMethod(s, "update");

  // The right side comes first, from far to near, then the left side from near to far
  s->scene.track_vertices = QVector<QPointF>{QPointF(600, 500), QPointF(600, 900), QPointF(400, 900), QPointF(400, 500)};

  QImage image(1000, 1000, QImage::Format_RGB32);
  image.fill(Qt::black);

  DrawingWidget widget(VISION_STREAM_ROAD);
  widget.resize(image.size());

  QPainter painter(&image);
  widget.drawLaneLines(painter, s);
  painter.end();

  QColor bottom = image.pixelColor(500, 880);
  QColor top = image.pixelColor(500, 520);

  REQUIRE(bottom.green() > bottom.red());
  REQUIRE(top.red() > top.green());
}

TEST_CASE("AnnotatedCameraWidget: set speed label") {
  auto [holds_one_speed, label] = GENERATE(table<bool, QString>({
    {false, "MAX"},
    {true, "SET"},
  }));

  uiState()->frogpilot_toggles["holds_one_speed"] = holds_one_speed;

  QImage image(1000, 1000, QImage::Format_RGB32);

  DrawingWidget widget(VISION_STREAM_ROAD);
  widget.resize(image.size());

  QPainter painter(&image);
  RecordingTranslator translator;

  widget.drawHud(painter);
  painter.end();

  CAPTURE(holds_one_speed);
  REQUIRE(translator.texts == QStringList{label});
}
