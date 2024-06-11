#include "frogpilot/selfdrive/ui/qt/offroad/frogpilot_error_log.h"

#include <QFile>
#include <QJsonDocument>

static QString get_error_text(const QJsonObject &error) {
  QDateTime last_happened = QDateTime::fromSecsSinceEpoch(error["timestamp"].toDouble());

  QStringList lines = {error["build"].toString(), error["message"].toString()};
  for (const QJsonValue &call : error["calls"].toArray()) {
    lines.append(call.toString());
  }

  QString text = "<b>" + (error["process"].toString() + ", " + timeAgo(last_happened)).toHtmlEscaped() + "</b>";
  for (const QString &line : lines) {
    text += "<br>" + line.toHtmlEscaped();
  }

  return text;
}

void show_error_log(QWidget *parent) {
  QString path;
  if (Hardware::PC()) {
    path = QString::fromStdString(Path::comma_home() + "/error_log.json");
  } else {
    path = "/data/frogpilot/error_log.json";
  }

  QFile file(path);

  QStringList texts;
  if (file.open(QIODevice::ReadOnly)) {
    for (const QJsonValue &error : QJsonDocument::fromJson(file.readAll()).array()) {
      texts.append(get_error_text(error.toObject()));
    }
  }

  if (texts.isEmpty()) {
    ConfirmationDialog::alert(FrogPilotPanel::tr("There are no errors to show."), parent);
  } else {
    ConfirmationDialog::rich(texts.join("<br><br>"), parent);
  }
}
