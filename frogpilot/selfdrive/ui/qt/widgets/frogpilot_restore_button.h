#pragma once

#include <QPushButton>

class FrogPilotRestoreButton : public QPushButton {
  Q_OBJECT

public:
  explicit FrogPilotRestoreButton(QPushButton *reboot_btn);
};
