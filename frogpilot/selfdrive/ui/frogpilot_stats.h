#pragma once

#include <QJsonArray>
#include <QJsonObject>

int get_stat_number(bool is_metric, const QString &kind, double amount);

QJsonArray get_stats_rows(const QJsonArray &shown_stats);

QJsonObject get_stats();

QString get_number_text(int number);

void reset_stats();
