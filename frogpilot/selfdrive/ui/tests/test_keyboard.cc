#include "catch2/catch.hpp"

#include "selfdrive/ui/qt/widgets/keyboard.h"

QStringList type(const std::vector<QString> &keys) {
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
  }

  return typed;
}

TEST_CASE("Keyboard: caps lock") {
  REQUIRE(type({"⇧", "⇧", "A", "-", "B", "⇪", "c"}) == QStringList{"A", "-", "B", "c"});
}
