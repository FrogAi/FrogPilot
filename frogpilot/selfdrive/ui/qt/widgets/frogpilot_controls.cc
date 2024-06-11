#include "frogpilot/selfdrive/ui/qt/widgets/frogpilot_controls.h"

#include <cmath>

#include <QJsonDocument>

#include "frogpilot/selfdrive/ui/frogpilot_ui.h"
#include "frogpilot/selfdrive/ui/qt/offroad/frogpilot_settings.h"

const int FAST_STEPS = 5;         // steps, a held button moves this many at once from the first multiple of it past this many single steps
const int REPEAT_INTERVAL = 150;  // ms, between a held button's steps

static bool any_shown(const QJsonArray &entries) {
  for (const QJsonValue &entry : entries) {
    if (entry["key"].isString()) {
      if (uiState()->frogpilot_toggles.value("applies")[entry["key"].toString()].toBool()) {
        return true;
      }
    } else if (!entry["rows"].isArray() || any_shown(entry["rows"].toArray())) {
      return true;
    }
  }

  return false;
}

FrogPilotButtonsControl::FrogPilotButtonsControl(const QString &title, const QString &desc, const QString &icon, const QVector<QPushButton *> &buttons)
    : AbstractControl(title, desc, icon) {
  for (QPushButton *button : buttons) {
    hlayout->addWidget(button);
  }
}

FrogPilotButtonsToggleControl::FrogPilotButtonsToggleControl(const QString &param, const QString &title, const QString &desc, const QString &icon,
                                                             const QVector<QPushButton *> &row_buttons)
    : ParamControl(param, title, desc, icon), buttons(row_buttons) {
  for (QPushButton *button : buttons) {
    hlayout->insertWidget(hlayout->indexOf(&toggle), button);

    QObject::connect(this, &ToggleControl::toggleFlipped, button, &QPushButton::setEnabled);
  }
}

void FrogPilotButtonsToggleControl::showEvent(QShowEvent *event) {
  ParamControl::showEvent(event);

  for (QPushButton *button : buttons) {
    button->setEnabled(toggle.on);
  }
}

FrogPilotListWidget::FrogPilotListWidget(QWidget *parent) : ListWidget(parent) {
  // Without this, Qt spreads a few rows down the screen
  static_cast<QVBoxLayout *>(layout())->setStretch(1, 1);
}

void FrogPilotListWidget::refresh() {
  for (const auto &[widget, entries] : shown_with) {
    widget->setVisible(any_shown(entries));
  }
}

void FrogPilotListWidget::showWith(QWidget *widget, const QJsonArray &entries) {
  shown_with.append({widget, entries});
}

// Stock also draws a line under the last row that shows when a hidden one comes after it
void FrogPilotListWidget::paintEvent(QPaintEvent *event) {
  QPainter p(this);
  p.setPen(Qt::gray);
  QLayout *inner_layout = layout()->itemAt(0)->layout();
  QRect r;
  for (int i = 0; i < inner_layout->count(); ++i) {
    if (inner_layout->itemAt(i)->widget()->isVisible()) {
      if (r.isValid()) {
        int bottom = r.bottom() + inner_layout->spacing() / 2;
        p.drawLine(r.left() + 40, bottom, r.right() - 40, bottom);
      }
      r = inner_layout->itemAt(i)->geometry();
    }
  }
}

void FrogPilotListWidget::showEvent(QShowEvent *event) {
  refresh();
}

FrogPilotNumberControl::FrogPilotNumberControl(const QString &param, const QString &title, const QString &desc, double lowest, double highest,
                                               double step_size, const QString &unit_text, const QString &text_at_zero,
                                               const QString &first_press_warning, QWidget *settings_panel)
    : InitialCruiseSpeedControl(title, desc, ""), maximum(highest), minimum(lowest), step(step_size), key(param.toStdString()), unit(unit_text),
      warning(first_press_warning), zero_text(text_at_zero), panel(settings_panel) {
  decimals = QString::number(step).section(".", 1).size();

  for (QPushButton *button : {&decrease_btn, &increase_btn}) {
    button->installEventFilter(this);
    button->setAutoRepeatInterval(REPEAT_INTERVAL);
    button->setFixedWidth(150);
  }

  hlayout->insertWidget(hlayout->indexOf(&decrease_btn), &speed_label);

  speed_label.setMaximumWidth(QWIDGETSIZE_MAX);
  speed_label.setMinimumWidth(0);
  speed_label.setStyleSheet("font-size: 50px; font-weight: 400; color: #E0E879;");
}

bool FrogPilotNumberControl::eventFilter(QObject *object, QEvent *event) {
  if (event->type() == QEvent::MouseButtonDblClick || event->type() == QEvent::MouseButtonPress) {
    held_steps = 0;
  } else if (event->type() == QEvent::MouseButtonRelease) {
    // Queued, since a tap only changes the number once the button gets this
    QMetaObject::invokeMethod(this, &FrogPilotNumberControl::save, Qt::QueuedConnection);
  }

  return InitialCruiseSpeedControl::eventFilter(object, event);
}

void FrogPilotNumberControl::adjustSpeed(int delta) {
  // Qt clicks a held button each time it repeats, and once more when it's let go
  const bool held = decrease_btn.isDown() || increase_btn.isDown();

  if (!warning.isEmpty()) {
    if (!held) {
      const QString text = warning;

      warning.clear();

      // The panel holds the warning, since this row is deleted when a drive starts
      ConfirmationDialog::rich(text, panel);
    }

    return;
  }

  int change = delta / 5;

  if (held) {
    if (held_steps > FAST_STEPS && std::lround(value / step) % FAST_STEPS == 0) {
      change *= FAST_STEPS;
    }

    held_steps++;
  } else if (held_steps > 0) {
    return;
  }

  // Rounded, since steps such as 0.1 don't add up exactly
  setValue(std::round((value + change * step) * 1e10) / 1e10);
}

void FrogPilotNumberControl::hideEvent(QHideEvent *event) {
  InitialCruiseSpeedControl::hideEvent(event);

  save();
}

void FrogPilotNumberControl::showEvent(QShowEvent *event) {
  saved_value = std::atof(params.get(key).c_str());

  setValue(saved_value);
}

void FrogPilotNumberControl::save() {
  if (value != saved_value) {
    params.put(key, QString::number(value, 'f', decimals).toStdString());
    saved_value = value;

    // The settings window asks for this before its pages hide
    request_toggles_update();
  }
}

void FrogPilotNumberControl::setValue(double new_value) {
  value = std::clamp(new_value, minimum, maximum);

  decrease_btn.setEnabled(value > minimum);
  increase_btn.setEnabled(value < maximum);

  if (value == 0. && !zero_text.isEmpty()) {
    speed_label.setText(zero_text);
  } else {
    speed_label.setText(QString::number(value, 'f', decimals) + unit);
  }
}

FrogPilotPickerControl::FrogPilotPickerControl(const QString &title, const QString &desc, const QJsonValue &menu_row, QWidget *settings_panel)
    : ButtonControl(title, SoftwarePanel::tr("SELECT"), desc), row(menu_row), panel(settings_panel) {
  no_pick = FrogPilotPanel::tr(row["no_pick"].toString().toUtf8());

  pick = QJsonDocument::fromJson(QByteArray::fromStdString(params.get(row["key"].toString().toStdString()))).object();

  setEnabled(!uiState()->engaged());
  showPick();

  QObject::connect(this, &ButtonControl::clicked, this, &FrogPilotPickerControl::openGroups);
  QObject::connect(uiState(), &UIState::engagedChanged, this, [this](bool engaged) {
    setEnabled(!engaged);
  });
}

QString FrogPilotPickerControl::select(const QString &list_title, const QStringList &names, const QString &current) {
  // The panel holds the list, since this row is deleted when a drive starts
  const QString name = MultiOptionDialog::getSelection(list_title, names, current, panel);

  // openpilot can engage while the list is open
  if (uiState()->engaged()) {
    return "";
  } else {
    return name;
  }
}

void FrogPilotPickerControl::openGroups() {
  const std::string file = util::read_file("../../frogpilot/selfdrive/ui/qt/offroad/" + row["options"].toString().toStdString());

  const QJsonArray groups = QJsonDocument::fromJson(QByteArray::fromStdString(file)).array();

  QStringList names = {no_pick};
  for (const QJsonValue &group : groups) {
    names.append(group["name"].toString());
  }

  const int selected = names.indexOf(select(FrogPilotPanel::tr(row["group_title"].toString().toUtf8()), names, ""));

  if (selected > 0) {
    openOptions(groups[selected - 1]["options"].toArray());
  } else if (selected == 0 && !pick.isEmpty()) {
    save({});
  }
}

void FrogPilotPickerControl::openOptions(const QJsonArray &options) {
  QString current;
  QStringList names;
  for (const QJsonValue &option : options) {
    names.append(option["name"].toString());

    if (option == pick) {
      current = pick["name"].toString();
    }
  }

  const int selected = names.indexOf(select(FrogPilotPanel::tr(row["options_title"].toString().toUtf8()), names, current));

  if (selected >= 0) {
    save(options[selected].toObject());
  }
}

void FrogPilotPickerControl::save(const QJsonObject &new_pick) {
  const std::string key = row["key"].toString().toStdString();

  pick = new_pick;

  if (pick.isEmpty()) {
    params.remove(key);
  } else {
    params.put(key, QJsonDocument(pick).toJson(QJsonDocument::Compact).toStdString());
    params.remove(row["notice"].toString().toStdString());
  }

  params.putBool("OnroadCycleRequested", true);

  showPick();
}

void FrogPilotPickerControl::showPick() {
  if (pick.isEmpty()) {
    setValue(no_pick);
  } else {
    setValue(pick["name"].toString());
  }
}
