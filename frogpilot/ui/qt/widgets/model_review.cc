#include "frogpilot/ui/qt/widgets/model_review.h"

static QLabel *addLabel(QVBoxLayout *layout, const QString &text, int fontSize, QWidget *parent) {
  QLabel *label = new QLabel(text, parent);
  label->setAlignment(Qt::AlignCenter);
  label->setStyleSheet(QString("QLabel { color: #FFFFFF; font-size: %1px; font-weight: bold; }").arg(fontSize));
  label->setWordWrap(true);
  layout->addWidget(label);
  return label;
}

static QLabel *addStat(QGridLayout *layout, int row, int column, const QString &title, QWidget *parent) {
  QVBoxLayout *statLayout = new QVBoxLayout();

  QLabel *titleLabel = new QLabel(title, parent);
  titleLabel->setAlignment(Qt::AlignCenter);
  titleLabel->setStyleSheet("QLabel { color: #AAAAAA; font-size: 40px; font-weight: 600; }");
  statLayout->addWidget(titleLabel);

  QLabel *valueLabel = addLabel(statLayout, "", 75, parent);
  layout->addLayout(statLayout, row, column);
  return valueLabel;
}

FrogPilotModelReview::FrogPilotModelReview(QWidget *parent) : QFrame(parent) {
  mainLayout = new QStackedLayout(this);

  QWidget *ratingWidget = new QWidget(this);
  QVBoxLayout *ratingLayout = new QVBoxLayout(ratingWidget);
  ratingLayout->setContentsMargins(50, 25, 50, 25);

  ratingLayout->addStretch(1);
  addLabel(ratingLayout, tr("How would you rate that drive?"), 50, this);

  QHBoxLayout *ratingButtons = new QHBoxLayout();
  ratingButtons->setSpacing(25);

  const QList<QPair<QString, int>> ratings {
    {QStringLiteral("🤩"), 100},
    {QStringLiteral("🙂"), 80},
    {QStringLiteral("🤔"), 60},
    {QStringLiteral("🙁"), 40},
    {QStringLiteral("🤕"), 20}
  };

  for (const auto &[emoji, rating] : ratings) {
    QPushButton *ratingButton = new QPushButton(emoji, this);
    ratingButton->setFixedSize(150, 150);
    ratingButton->setObjectName("ratingButton");
    QObject::connect(ratingButton, &QPushButton::clicked, [score = rating, this]() {
      rateDrive(score);
    });
    ratingButtons->addWidget(ratingButton);
  }

  ratingLayout->addLayout(ratingButtons);
  ratingLayout->addStretch(1);

  blacklistLabel = addLabel(ratingLayout, tr("Blacklist this model to remove it from rotation"), 40, this);

  blacklistButton = new QPushButton(tr("Blacklist Model"), this);
  blacklistButton->setFixedSize(600, 100);
  blacklistButton->setObjectName("blacklistButton");
  QObject::connect(blacklistButton, &QPushButton::clicked, [this]() {
    QStringList blacklistedModels = QString::fromStdString(params.get("BlacklistedModels")).split(",", QString::SkipEmptyParts);
    if (!blacklistedModels.contains(driveModel)) {
      blacklistedModels.append(driveModel);
      params.put("BlacklistedModels", blacklistedModels.join(",").toStdString());

      frogpilotUIState()->updateToggles();
    }

    resultLabel->setText(tr("Model successfully blacklisted!"));
    resultLabel->setVisible(true);
    statsWidget->setVisible(false);
    mainLayout->setCurrentIndex(1);
  });
  ratingLayout->addWidget(blacklistButton, 0, Qt::AlignCenter);

  mainLayout->addWidget(ratingWidget);

  QWidget *resultWidget = new QWidget(this);
  QVBoxLayout *resultLayout = new QVBoxLayout(resultWidget);
  resultLayout->setContentsMargins(50, 25, 50, 25);

  resultLayout->addStretch(1);
  addLabel(resultLayout, tr("Model used during that drive:"), 50, this);
  modelLabel = addLabel(resultLayout, "", 65, this);
  resultLabel = addLabel(resultLayout, "", 50, this);

  statsWidget = new QWidget(this);
  QGridLayout *statsLayout = new QGridLayout(statsWidget);
  modelRankLabel = addStat(statsLayout, 0, 0, tr("Model Rank"), statsWidget);
  modelRatingLabel = addStat(statsLayout, 0, 1, tr("Model Rating"), statsWidget);
  modelDrivesLabel = addStat(statsLayout, 1, 0, tr("Model Drives"), statsWidget);
  totalDrivesLabel = addStat(statsLayout, 1, 1, tr("Total Drives"), statsWidget);
  resultLayout->addWidget(statsWidget);
  resultLayout->addStretch(1);

  mainLayout->addWidget(resultWidget);

  setStyleSheet(R"(
    FrogPilotModelReview {
      background-color: #333333;
    }
    QPushButton#blacklistButton {
      background-color: #444444;
      border-radius: 12px;
      color: #C92231;
      font-size: 45px;
      font-weight: bold;
    }
    QPushButton#ratingButton {
      background-color: #444444;
      border-radius: 12px;
      font-size: 100px;
    }
  )");

  QObject::connect(device(), &Device::interactiveTimeout, [this]() {
    if (isVisible()) {
      emit driveRated();
    }
  });
  QObject::connect(uiState(), &UIState::offroadTransition, [this](bool offroad) {
    if (!offroad) {
      const QJsonObject &frogpilot_toggles = frogpilotUIState()->frogpilot_scene.frogpilot_toggles;

      driveModel = frogpilot_toggles.value("model").toString();
      driveModelName = frogpilot_toggles.value("model_name").toString();
      driveRandomized = frogpilot_toggles.value("model_randomizer").toBool();
      driveTimer.start();

      modelLabel->setText(driveModelName);
      mainLayout->setCurrentIndex(0);
    }
  });
}

bool FrogPilotModelReview::reviewReady() {
  return driveTimer.isValid() && driveTimer.elapsed() > 15 * 60 * 1000 && driveRandomized;
}

void FrogPilotModelReview::mousePressEvent(QMouseEvent *e) {
  if (mainLayout->currentIndex() == 1) {
    emit driveRated();
  }
}

void FrogPilotModelReview::showEvent(QShowEvent *event) {
  QStringList blacklisted_models = QString::fromStdString(params.get("BlacklistedModels")).split(",", QString::SkipEmptyParts);

  QDir models_dir("/data/models/openpilot-0_10_3");

  int selectable_models;
  if (blacklisted_models.contains("crumbly-cheddar-model")) {
    selectable_models = 0;
  } else {
    selectable_models = 1;
  }

  for (const QString &model_id : frogpilotUIState()->frogpilot_scene.frogpilot_toggles.value("available_models").toObject().keys()) {
    if (models_dir.exists(model_id) && !blacklisted_models.contains(model_id)) {
      selectable_models++;
    }
  }

  blacklistButton->setVisible(selectable_models > 1);
  blacklistLabel->setVisible(selectable_models > 1);
}

void FrogPilotModelReview::rateDrive(int rating) {
  QJsonObject model_drives_and_scores = QJsonDocument::fromJson(QByteArray::fromStdString(params.get("ModelDrivesAndScores"))).object();
  QJsonObject model_data = model_drives_and_scores.value(driveModelName).toObject();

  int drives = model_data.value("Drives").toInt() + 1;
  double score = (model_data.value("Score").toDouble() * (drives - 1) + rating) / drives;

  model_data["Drives"] = drives;
  model_data["Score"] = score;
  model_drives_and_scores[driveModelName] = model_data;

  params.put("ModelDrivesAndScores", QJsonDocument(model_drives_and_scores).toJson(QJsonDocument::Compact).toStdString());

  QStringList models = {"Crumbly Cheddar Model"};
  for (const QJsonValue &model : frogpilotUIState()->frogpilot_scene.frogpilot_toggles.value("available_models").toObject()) {
    models.append(model.toString());
  }

  int rank = 1;
  int total_drives = 0;
  for (const QString &model : models) {
    QJsonObject data = model_drives_and_scores.value(model).toObject();
    double model_score = data.value("Score").toDouble();

    if (model_score > score || (model_score == score && model < driveModelName)) {
      rank++;
    }

    total_drives += data.value("Drives").toInt();
  }

  modelRankLabel->setText(tr("#%1").arg(rank));
  modelRatingLabel->setText(tr("%1%").arg(qRound(score)));

  if (drives == 1) {
    modelDrivesLabel->setText(tr("%1 Drive").arg(drives));
  } else {
    modelDrivesLabel->setText(tr("%1 Drives").arg(drives));
  }

  if (total_drives == 1) {
    totalDrivesLabel->setText(tr("%1 Total Drive").arg(total_drives));
  } else {
    totalDrivesLabel->setText(tr("%1 Total Drives").arg(total_drives));
  }

  resultLabel->setVisible(false);
  statsWidget->setVisible(true);
  mainLayout->setCurrentIndex(1);
}
