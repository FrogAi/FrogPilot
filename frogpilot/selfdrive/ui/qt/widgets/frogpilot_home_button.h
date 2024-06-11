#pragma once

#include <QOpenGLWidget>

#include "frogpilot/selfdrive/ui/qt/frogpilot_animation.h"

class FrogPilotHomeButton : public QOpenGLWidget {
  Q_OBJECT

public:
  explicit FrogPilotHomeButton(QWidget *parent = nullptr);

  void tap();
  void updateState(bool onroad, bool button_pressed);

  QImage canvas;

private:
  void paintGL() override;
  void play(FrogPilotAnimation *next_animation, uint64_t first_frame);

  bool pressed = false;

  uint64_t start_frame = 0;

  FrogPilotAnimation bookmarked;
  FrogPilotAnimation flag;
  FrogPilotAnimation home;

  QImage previous_canvas;

  FrogPilotAnimation *animation = nullptr;
};
