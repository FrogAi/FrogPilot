#pragma once

#include <cmath>

#include "common/util.h"
#include "selfdrive/ui/qt/api.h"
#include "selfdrive/ui/ui.h"

const int ONROAD_FETCH_WINDOW = 300;  // seconds to also fetch onroad after the device panel is shown

class RequestRepeater : public HttpRequest {
public:
  RequestRepeater(QObject *parent, const QString &requestURL, const QString &cacheKey = "", int period = 0, bool while_onroad=false);
  void startOnroadFetchWindow() { onroad_fetch_window_start = seconds_since_boot(); }

private:
  Params params;
  QTimer *timer;
  QString prevResp;
  double onroad_fetch_window_start = -INFINITY;
};
