#pragma once

#include <QFrame>

#include "common/params.h"

class FrogPilotShareDataPage : public QFrame {
  Q_OBJECT

public:
  explicit FrogPilotShareDataPage(QWidget *parent = 0);

signals:
  void answered();

private:
  void answer(bool share);

  Params params;
};
