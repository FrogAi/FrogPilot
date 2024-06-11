#include "frogpilot/selfdrive/ui/qt/widgets/frogpilot_home_button.h"

#include "selfdrive/ui/ui.h"

#include "frogpilot/selfdrive/ui/qt/frogpilot_theme.h"

const float FADE_TIME = 0.2;  // s, a change from one picture to another

const QColor SIDEBAR_COLOR(57, 57, 57);

// A widget of its own, since drawing a part of the sidebar again in every frame took five times as long on the C3
FrogPilotHomeButton::FrogPilotHomeButton(QWidget *parent) : QOpenGLWidget(parent), bookmarked(THEME_DIR + "icons/button_bookmarked.png"),
                                                            flag(THEME_DIR + "icons/button_flag.png"), home(THEME_DIR + "icons/button_home.png") {
  QSurfaceFormat surface_format = format();
  surface_format.setSamples(0);
  setFormat(surface_format);
}

void FrogPilotHomeButton::tap() {
  play(&bookmarked, uiState()->sm->frame + 1);
}

void FrogPilotHomeButton::updateState(bool onroad, bool button_pressed) {
  const uint64_t ui_frame = uiState()->sm->frame;

  int frame = ui_frame - start_frame;

  FrogPilotAnimation *next_animation;
  if (!onroad) {
    next_animation = &home;
  } else if (animation == &bookmarked && frame < bookmarked.plays * bookmarked.play_frames) {
    next_animation = &bookmarked;
  } else {
    next_animation = &flag;
  }

  if (animation != next_animation) {
    play(next_animation, ui_frame);

    frame = 0;
  }

  canvas = QImage(size(), QImage::Format_RGB32);
  canvas.fill(SIDEBAR_COLOR);

  QPainter p(&canvas);
  animation->draw(p, frame, 0, 0);

  const float mix = (frame + 1) / (FADE_TIME * UI_FREQ);

  if (mix < 1 && !previous_canvas.isNull()) {
    p.setOpacity(1 - mix);
    p.drawImage(0, 0, previous_canvas);
  }

  pressed = button_pressed;

  update();
}

void FrogPilotHomeButton::paintGL() {
  QPainter p(this);
  p.fillRect(rect(), SIDEBAR_COLOR);

  if (pressed) {
    p.setOpacity(0.65);
  }

  p.drawImage(0, 0, canvas);
}

void FrogPilotHomeButton::play(FrogPilotAnimation *next_animation, uint64_t first_frame) {
  animation = next_animation;
  previous_canvas = canvas;
  start_frame = first_frame;
}
