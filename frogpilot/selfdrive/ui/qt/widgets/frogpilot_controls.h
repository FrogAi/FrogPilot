#pragma once

#include <QJsonArray>
#include <QJsonObject>

#include "selfdrive/ui/qt/offroad/settings.h"

class FrogPilotButtonsControl : public AbstractControl {
  Q_OBJECT

public:
  FrogPilotButtonsControl(const QString &title, const QString &desc, const QString &icon, const QVector<QPushButton *> &buttons);
};

class FrogPilotButtonsToggleControl : public ParamControl {
  Q_OBJECT

public:
  FrogPilotButtonsToggleControl(const QString &param, const QString &title, const QString &desc, const QString &icon,
                                const QVector<QPushButton *> &row_buttons);

  void showEvent(QShowEvent *event) override;

private:
  QVector<QPushButton *> buttons;
};

class FrogPilotListWidget : public ListWidget {
  Q_OBJECT

public:
  explicit FrogPilotListWidget(QWidget *parent);

  void refresh();
  void showWith(QWidget *widget, const QJsonArray &entries);

  int scroll_position = 0;

  QMap<QString, AbstractControl *> unseen_rows;

  QVector<QLabel *> shown_labels;

protected:
  void paintEvent(QPaintEvent *event) override;
  void showEvent(QShowEvent *event) override;

private:
  QVector<std::pair<QWidget *, QJsonArray>> shown_with;
};

class FrogPilotNumberControl : public InitialCruiseSpeedControl {
  Q_OBJECT

public:
  FrogPilotNumberControl(const QString &param, const QString &title, const QString &desc, double lowest, double highest, double step_size,
                         const QString &unit_text, const QString &text_at_zero = "", const QString &first_press_warning = "",
                         QWidget *settings_panel = nullptr);

protected:
  bool eventFilter(QObject *object, QEvent *event) override;

  void adjustSpeed(int delta) override;
  void hideEvent(QHideEvent *event) override;
  void showEvent(QShowEvent *event) override;

private:
  void save();
  void setValue(double new_value);

  int decimals = 0;
  int held_steps = 0;

  double maximum = 0.;
  double minimum = 0.;
  double saved_value = 0.;
  double step = 0.;
  double value = 0.;

  std::string key;

  QString unit;
  QString warning;
  QString zero_text;

  QWidget *panel;
};

class FrogPilotPickerControl : public ButtonControl {
  Q_OBJECT

public:
  FrogPilotPickerControl(const QString &title, const QString &desc, const QJsonValue &menu_row, QWidget *settings_panel);

private:
  QString select(const QString &list_title, const QStringList &names, const QString &current);

  void openGroups();
  void openOptions(const QJsonArray &options);
  void save(const QJsonObject &new_pick);
  void showPick();

  Params params;

  QJsonObject pick;

  QJsonValue row;

  QString no_pick;

  QWidget *panel;
};
