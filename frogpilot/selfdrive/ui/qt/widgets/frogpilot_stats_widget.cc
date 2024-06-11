#include "frogpilot/selfdrive/ui/qt/widgets/frogpilot_stats_widget.h"

#include <QJsonDocument>
#include <QVBoxLayout>

#include "selfdrive/ui/qt/util.h"
#include "selfdrive/ui/ui.h"

#include "frogpilot/selfdrive/ui/frogpilot_stats.h"

// A group's numbers from left to right, each with its kind
const std::vector<std::pair<QString, QString>> STATS = {
  {"FrogPilotDrives", "count"},
  {"FrogPilotMeters", "distance"},
  {"FrogPilotSeconds", "time"},
};

static QJsonObject convert_openpilot_stats(const QJsonValue &stats) {
  return {
    {"FrogPilotDrives", stats["routes"]},
    {"FrogPilotMeters", stats["distance"].toDouble() / METER_TO_MILE},
    {"FrogPilotSeconds", stats["minutes"].toDouble() * 60},
  };
}

FrogPilotStatsWidget::FrogPilotStatsWidget(QWidget *parent) : QFrame(parent) {
  QVBoxLayout *main_layout = new QVBoxLayout(this);
  main_layout->setContentsMargins(50, 25, 50, 20);
  main_layout->setSpacing(0);

  all_time_numbers = newGroup(tr("ALL TIME"), "white");
  past_week_numbers = newGroup(tr("PAST WEEK"), "white");
  frogpilot_numbers = newGroup(tr("FROGPILOT"), "#178644");

  setStyleSheet(R"(
    FrogPilotStatsWidget {
      border-radius: 10px;
      background-color: #333333;
    }
  )");

  openpilot_stats = QJsonDocument::fromJson(QByteArray::fromStdString(params.get("ApiCache_DriveStats"))).object();

  request = new HttpRequest(this);

  QObject::connect(request, &HttpRequest::requestDone, this, &FrogPilotStatsWidget::setOpenpilotStats);
  QObject::connect(device(), &Device::displayPowerChanged, this, [=](bool on) {
    if (on && isVisible()) {
      outdated = true;

      refresh();
    }
  });
}

void FrogPilotStatsWidget::refresh() {
  const bool is_metric = params.getBool("IsMetric");

  for (QLabel *label : distance_labels) {
    if (is_metric) {
      label->setText(tr("KM"));
    } else {
      label->setText(tr("Miles"));
    }
  }

  showStats(is_metric, frogpilot_numbers, get_stats());

  if (!openpilot_stats.isEmpty()) {
    showStats(is_metric, all_time_numbers, convert_openpilot_stats(openpilot_stats["all"]));
    showStats(is_metric, past_week_numbers, convert_openpilot_stats(openpilot_stats["week"]));
  }

  const SubMaster &sm = *(uiState()->sm);

  if (outdated && device()->isAwake() && sm["deviceState"].getDeviceState().getNetworkType() != cereal::DeviceState::NetworkType::NONE &&
      util::system_time_valid()) {
    if (std::optional<QString> dongle_id = getDongleId()) {
      request->sendRequest(CommaApi::BASE_URL + "/v1.1/devices/" + *dongle_id + "/stats");
    }
  }
}

void FrogPilotStatsWidget::showEvent(QShowEvent *event) {
  outdated = true;
}

QLabel *FrogPilotStatsWidget::newLabel(const QString &text, const QString &style) {
  QLabel *label = new QLabel(text);
  label->setStyleSheet(style);

  return label;
}

QVector<QLabel *> FrogPilotStatsWidget::newGroup(const QString &title, const QString &title_color) {
  QGridLayout *group_layout = new QGridLayout;
  group_layout->setContentsMargins(0, 0, 0, 28);
  group_layout->setSpacing(0);
  static_cast<QVBoxLayout *>(layout())->addLayout(group_layout, 1);

  group_layout->addWidget(newLabel(title, "font-size: 50px; font-weight: 500; color: " + title_color + ";"), 0, 0, 1, -1);

  const QStringList labels = {tr("Drives"), "", tr("Hours")};

  QVector<QLabel *> numbers;
  for (int i = 0; i < labels.size(); ++i) {
    numbers.append(newLabel(tr("--"), "font-size: 65px; font-weight: 400; color: white;"));
    group_layout->addWidget(numbers.last(), 1, i);

    QLabel *label = newLabel(labels[i], "font-size: 50px; font-weight: 400; color: #A0A0A0;");
    group_layout->addWidget(label, 2, i);
    group_layout->setColumnStretch(i, 1);

    if (labels[i].isEmpty()) {
      distance_labels.append(label);
    }
  }

  return numbers;
}

void FrogPilotStatsWidget::setOpenpilotStats(const QString &response, bool success) {
  const QJsonObject stats = QJsonDocument::fromJson(response.toUtf8()).object();

  if (success && stats.contains("all")) {
    outdated = false;

    if (stats != openpilot_stats) {
      openpilot_stats = stats;

      params.put("ApiCache_DriveStats", response.toStdString());

      refresh();
    }
  }
}

void FrogPilotStatsWidget::showStats(bool is_metric, const QVector<QLabel *> &numbers, const QJsonObject &stats) {
  for (int i = 0; i < numbers.size(); ++i) {
    const auto &[key, kind] = STATS[i];

    numbers[i]->setText(get_number_text(get_stat_number(is_metric, kind, stats[key].toDouble())));
  }
}
