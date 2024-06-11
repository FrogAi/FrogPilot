#pragma once

#include <QLabel>

#include "common/params.h"
#include "selfdrive/ui/qt/api.h"

class FrogPilotStatsWidget : public QFrame {
  Q_OBJECT

public:
  explicit FrogPilotStatsWidget(QWidget *parent = nullptr);

  void refresh();

protected:
  void showEvent(QShowEvent *event) override;

private:
  QLabel *newLabel(const QString &text, const QString &style);

  QVector<QLabel *> newGroup(const QString &title, const QString &title_color);

  void setOpenpilotStats(const QString &response, bool success);
  void showStats(bool is_metric, const QVector<QLabel *> &numbers, const QJsonObject &stats);

  bool outdated = true;

  Params params;

  QJsonObject openpilot_stats;

  QVector<QLabel *> all_time_numbers;
  QVector<QLabel *> distance_labels;
  QVector<QLabel *> frogpilot_numbers;
  QVector<QLabel *> past_week_numbers;

  HttpRequest *request;
};
