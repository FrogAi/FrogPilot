#pragma once

#include "selfdrive/ui/ui.h"

QColor theme_color(const QString &name, const QColor &stock_color);

void frogpilot_update_state(UIState *s);
void request_toggles_update();
