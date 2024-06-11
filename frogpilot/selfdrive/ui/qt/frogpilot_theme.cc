#include "frogpilot/selfdrive/ui/qt/frogpilot_theme.h"

#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>

FrogPilotTheme::FrogPilotTheme() : settings_button(THEME_DIR + "icons/button_settings.png"), turn_signal(THEME_DIR + "signals/turn_signal.png"),
                                   turn_signal_blindspot(THEME_DIR + "signals/turn_signal_blindspot.png") {
  QFile file(THEME_DIR + "colors/colors.json");
  file.open(QIODevice::ReadOnly);

  const QJsonObject theme_colors = QJsonDocument::fromJson(file.readAll()).object();

  for (const QString &name : theme_colors.keys()) {
    const QJsonValue color = theme_colors[name];

    colors[name] = QColor(color["red"].toInt(), color["green"].toInt(), color["blue"].toInt(), color["alpha"].toInt());
  }
}
