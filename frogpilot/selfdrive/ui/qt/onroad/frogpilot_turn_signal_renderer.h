#pragma once

#include <optional>
#include <utility>

#include "selfdrive/ui/ui.h"

class FrogPilotTurnSignalRenderer {
public:
  bool draw(QPainter &p, const UIState &s, const QSize &road_view, bool has_map_button);

  void reset();

  cereal::ControlsState::AlertSize alert_size = cereal::ControlsState::AlertSize::NONE;

private:
  std::vector<int> getCrossingOffsets(const FrogPilotAnimation &animation, int road_width);

  void updateLift();

  int frame = 0;

  float lift = 0.0f;

  std::optional<std::pair<bool, bool>> signal;
};
