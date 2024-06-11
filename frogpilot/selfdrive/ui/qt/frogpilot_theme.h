#pragma once

#include <QColor>
#include <QMap>

#include "frogpilot/selfdrive/ui/qt/frogpilot_animation.h"

const QString THEME_DIR = "../../frogpilot/selfdrive/assets/themes/frog/";

class FrogPilotTheme {
public:
  FrogPilotTheme();

  QMap<QString, QColor> colors;

  FrogPilotAnimation settings_button;
  FrogPilotAnimation turn_signal;
  FrogPilotAnimation turn_signal_blindspot;
};
