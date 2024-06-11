#pragma once

#include "frogpilot/selfdrive/ui/qt/offroad/frogpilot_settings.h"

const char *const ERROR_LOG_BUTTON = QT_TRANSLATE_NOOP("FrogPilotPanel", "VIEW");
const char *const ERROR_LOG_DESCRIPTION = QT_TRANSLATE_NOOP(
  "FrogPilotPanel",
  "<b>See the last errors openpilot ran into.</b> The newest is at the top. "
  "When you ask for help with a problem, a photo of the log shows what went wrong. "
  "Private details such as your location and VIN are removed, but an error can name your car's model."
);
const char *const ERROR_LOG_TITLE = QT_TRANSLATE_NOOP("FrogPilotPanel", "Error Log");

void show_error_log(QWidget *parent);
