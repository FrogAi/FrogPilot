#include "frogpilot/selfdrive/ui/frogpilot_ui.h"

#include <QJsonDocument>

QColor theme_color(const QString &name, const QColor &stock_color) {
  UIState *s = uiState();

  if (s->theme == nullptr) {
    return stock_color;
  }

  QColor color = s->theme->colors[name];
  color.setAlphaF(stock_color.alphaF());

  return color;
}

void frogpilot_update_state(UIState *s) {
  SubMaster &sm = *(s->sm);

  if (sm.updated("frogpilotToggles")) {
    const char *toggles_json = sm["frogpilotToggles"].getFrogpilotToggles().getToggles().cStr();

    if (s->toggles_json != toggles_json) {
      s->toggles_json = toggles_json;
      s->frogpilot_toggles = QJsonDocument::fromJson(toggles_json).object();

      if (!s->frogpilot_toggles["custom_themes"].toBool()) {
        s->theme.reset();
      } else if (s->theme == nullptr) {
        s->theme = std::make_unique<FrogPilotTheme>();
      }

      emit s->frogpilotTogglesChanged();
    }
  }
}

void request_toggles_update() {
  MessageBuilder msg;
  msg.initEvent().initFrogpilotUIRequest().setUpdateToggles();

  uiState()->fppm->send("frogpilotUIRequest", msg);
}
