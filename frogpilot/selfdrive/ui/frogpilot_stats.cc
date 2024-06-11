#include "frogpilot/selfdrive/ui/frogpilot_stats.h"

#include <cmath>

#include <QCoreApplication>
#include <QDateTime>
#include <QJsonDocument>
#include <QLocale>

#include "common/params.h"
#include "common/util.h"

const double EARTH_CIRCUMFERENCE = 40075000;  // m, around the equator

static double get_tracked_time(const QJsonValue &stat, const QJsonObject &stats) {
  return stats[stat["tracked_time"].toString("TrackedTime")].toDouble();
}

static QString get_percentage_text(double part, double whole) {
  int percentage;
  if (whole == 0) {
    percentage = 0;
  } else {
    percentage = std::lrint(100 * part / whole);
  }

  return QCoreApplication::translate("FrogPilotStats", "%1%").arg(percentage);
}

static QString get_earth_text(double meters) {
  if (meters < EARTH_CIRCUMFERENCE) {
    return QCoreApplication::translate("FrogPilotStats", "That is %1 of the way around the Earth.").arg(get_percentage_text(meters, EARTH_CIRCUMFERENCE));
  }

  const QString laps = QString::number(meters / EARTH_CIRCUMFERENCE, 'f', 1).replace(".", QCoreApplication::translate("FrogPilotStats", "."));

  return QCoreApplication::translate("FrogPilotStats", "That is %1 times around the Earth.").arg(laps);
}

static QString get_time_text(double seconds) {
  const int minutes = std::lrint(seconds / 60);

  if (minutes < 60) {
    return QCoreApplication::translate("FrogPilotStats", "%n minute(s)", "", minutes);
  }

  const int hours = std::lrint(seconds / (60 * 60));

  return QCoreApplication::translate("FrogPilotStats", "%n hour(s)", "", hours).replace(QString::number(hours), get_number_text(hours));
}

static std::pair<double, QString> get_speed_unit(bool is_metric) {
  if (is_metric) {
    return {MS_TO_KPH, QCoreApplication::translate("FrogPilotStats", "%1 km/h")};
  } else {
    return {MS_TO_MPH, QCoreApplication::translate("FrogPilotStats", "%1 mph")};
  }
}

static QString get_average_speed_text(bool is_metric, const QJsonObject &stats) {
  const double seconds = stats["FrogPilotSeconds"].toDouble();

  if (seconds == 0) {
    return "--";
  }

  const auto &[conversion, unit] = get_speed_unit(is_metric);

  return unit.arg(std::lrint(stats["FrogPilotMeters"].toDouble() / seconds * conversion));
}

static QString get_set_speed_text(bool is_metric, const QJsonObject &times) {
  if (times.isEmpty()) {
    return "--";
  }

  const auto &[conversion, unit] = get_speed_unit(is_metric);

  QMap<int, double> shown_times;
  for (const QString &speed : times.keys()) {
    shown_times[std::lrint(speed.toDouble() * conversion)] += times[speed].toDouble();
  }

  const QMap<int, double>::const_iterator longest = std::max_element(shown_times.cbegin(), shown_times.cend());

  return QCoreApplication::translate("FrogPilotStats", "%1 (%2)").arg(unit.arg(longest.key()), get_time_text(longest.value()));
}

static QString get_stat_description(const QJsonValue &stat, const QJsonObject &stats) {
  if (stat["key"].toString() == "FrogPilotMeters") {
    return get_earth_text(stats["FrogPilotMeters"].toDouble());
  }

  const double tracked_time = get_tracked_time(stat, stats);

  QString description = QCoreApplication::translate("FrogPilotPanel", stat["description"].toString().toUtf8());
  if (tracked_time < stats["TrackedTime"].toDouble()) {
    description += " " + QCoreApplication::translate("FrogPilotStats", "This stat was added later, so it only covers your last %1 of driving.")
                             .arg(get_time_text(tracked_time));
  }

  return description;
}

static QString get_stat_text(bool is_metric, const QJsonValue &stat, const QJsonObject &stats) {
  const QString kind = stat["kind"].toString();

  const QJsonValue value = stats[stat["key"].toString()];

  if (kind == "average_speed") {
    return get_average_speed_text(is_metric, stats);
  } else if (kind == "set_speed") {
    return get_set_speed_text(is_metric, value.toObject());
  }

  double amount = value.toDouble();
  for (const QJsonValue &name : stat["names"].toArray()) {
    amount += value[name.toString()].toDouble();
  }

  if (kind == "acceleration") {
    const QString text = QString::number(amount, 'f', 2).replace(".", QCoreApplication::translate("FrogPilotStats", "."));

    return QCoreApplication::translate("FrogPilotStats", "%1 m/s²").arg(text);
  } else if (amount < 1000 && stat["short_units"].toBool() && is_metric) {
    const int meters = std::lrint(amount);

    return QCoreApplication::translate("FrogPilotStats", "%n meter(s)", "", meters).replace(QString::number(meters), get_number_text(meters));
  } else if (amount * METER_TO_MILE < 1 && stat["short_units"].toBool() && !is_metric) {
    const int feet = std::lrint(amount * METER_TO_FOOT);

    return QCoreApplication::translate("FrogPilotStats", "%n foot(s)", "", feet).replace(QString::number(feet), get_number_text(feet));
  } else if (kind == "time") {
    return get_time_text(amount);
  } else if (kind == "time_share") {
    return QCoreApplication::translate("FrogPilotStats", "%1 (%2)").arg(get_time_text(amount), get_percentage_text(amount, get_tracked_time(stat, stats)));
  }

  const int number = get_stat_number(is_metric, kind, amount);

  const QString text = get_number_text(number);

  if (kind == "distance" && is_metric) {
    return QCoreApplication::translate("FrogPilotStats", "%1 km").arg(text);
  } else if (kind == "distance") {
    return QCoreApplication::translate("FrogPilotStats", "%n mile(s)", "", number).replace(QString::number(number), text);
  } else {
    return text;
  }
}

int get_stat_number(bool is_metric, const QString &kind, double amount) {
  if (kind == "distance" && is_metric) {
    amount /= 1000;
  } else if (kind == "distance") {
    amount *= METER_TO_MILE;
  } else if (kind == "time") {
    amount /= 60 * 60;
  }

  return std::lrint(amount);
}

QJsonArray get_stats_rows(const QJsonArray &shown_stats) {
  const bool is_metric = Params().getBool("IsMetric");

  QJsonObject stats = get_stats();

  if (stats["Month"].toInt() != QDateTime::currentDateTimeUtc().date().month() && util::system_time_valid()) {
    stats["CurrentMonthsMeters"] = 0;
  }

  QJsonArray rows;
  for (const QJsonValue &stat : shown_stats) {
    if (stat["heading"].isString()) {
      rows.append(stat);
    } else {
      rows.append(QJsonObject{
        {"description", get_stat_description(stat, stats)},
        {"title", stat["title"]},
        {"value", get_stat_text(is_metric, stat, stats)},
      });
    }
  }

  return rows;
}

QJsonObject get_stats() {
  return QJsonDocument::fromJson(QByteArray::fromStdString(Params().get("FrogPilotStats"))).object();
}

QString get_number_text(int number) {
  return QLocale(QLocale::English).toString(number).replace(",", QCoreApplication::translate("FrogPilotStats", ","));
}

void reset_stats() {
  const QJsonObject stats = get_stats();

  QJsonObject kept;
  if (stats.contains("StatsMoveId")) {
    kept["StatsMoveId"] = stats["StatsMoveId"];
  }

  Params().put("FrogPilotStats", QJsonDocument(kept).toJson(QJsonDocument::Compact).toStdString());
}
