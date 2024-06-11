#include "frogpilot/selfdrive/ui/frogpilot_ui.h"

#include <QJsonDocument>

void frogpilot_update_state(UIState *s) {
  SubMaster &sm = *(s->sm);

  if (sm.updated("frogpilotToggles")) {
    const char *toggles_json = sm["frogpilotToggles"].getFrogpilotToggles().getToggles().cStr();

    if (s->toggles_json != toggles_json) {
      s->toggles_json = toggles_json;
      s->frogpilot_toggles = QJsonDocument::fromJson(toggles_json).object();

      emit s->frogpilotTogglesChanged();
    }
  }
}

void request_toggles_update() {
  MessageBuilder msg;
  msg.initEvent().initFrogpilotUIRequest().setUpdateToggles();

  uiState()->fppm->send("frogpilotUIRequest", msg);
}
