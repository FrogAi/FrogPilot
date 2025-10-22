#include "catch2/catch.hpp"

#include <QThread>

#include "selfdrive/ui/qt/widgets/keyboard.h"

QStringList type(const std::vector<QString> &keys, unsigned long key_delay) {
  Keyboard keyboard;

  QStringList typed;
  QObject::connect(&keyboard, &Keyboard::emitKey, [&](const QString &key) {
    typed << key;
  });

  for (const QString &key : keys) {
    for (KeyButton *button : keyboard.findChild<QStackedLayout *>()->currentWidget()->findChildren<KeyButton *>()) {
      if (button->text() == key) {
        button->click();
      }
    }

    QThread::msleep(key_delay);
  }

  return typed;
}

TEST_CASE("Keyboard: caps lock") {
  REQUIRE(type({"⇧", "⇧", "A", "-", "B", "⇪", "c"}, 0) == QStringList{"A", "-", "B", "c"});
}

TEST_CASE("Keyboard: hyphen and underscore") {
  REQUIRE(type({"123", "_", "#+=", "-"}, 0) == QStringList{"_", "-"});
}

TEST_CASE("Keyboard: shift") {
  REQUIRE(type({"⇧", "A", "b"}, 0) == QStringList{"A", "b"});
  REQUIRE(type({"⇧", "⇧", "a"}, 600) == QStringList{"a"});
}
