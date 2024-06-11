#include "frogpilot/selfdrive/ui/qt/onroad/frogpilot_turn_signal_renderer.h"

#include <cmath>

#include "selfdrive/ui/qt/onroad/buttons.h"

const float LIFT_TIME = 0.25;           // s, up over a small alert and back down
const float STILL_CROSSING_TIME = 2.0;  // s, for a theme whose crossing is a still picture

const int SMALL_ALERT_LIFT = 231;  // px, from the road view's bottom edge to the top of OnroadAlerts' small box

bool FrogPilotTurnSignalRenderer::draw(QPainter &p, const UIState &s, const QSize &road_view, bool has_map_button) {
  const SubMaster &sm = *(s.sm);
  const cereal::CarState::Reader car_state = sm["carState"].getCarState();

  const bool right = car_state.getRightBlinker();

  if (s.theme == nullptr || car_state.getLeftBlinker() == right || sm.rcv_frame("carState") <= s.scene.started_frame) {
    reset();

    return false;
  }

  updateLift();

  bool blindspot;
  if (right) {
    blindspot = car_state.getRightBlindspot();
  } else {
    blindspot = car_state.getLeftBlindspot();
  }

  const std::pair<bool, bool> new_signal(blindspot, right);

  if (signal == new_signal) {
    frame++;
  } else {
    frame = 0;
    signal = new_signal;
  }

  if (alert_size == cereal::ControlsState::AlertSize::MID || alert_size == cereal::ControlsState::AlertSize::FULL) {
    return false;
  }

  FrogPilotAnimation *animation;
  std::vector<int> offsets;
  if (blindspot) {
    animation = &s.theme->turn_signal_blindspot;

    int offset = animation->width;
    if (has_map_button && right == sm["driverMonitoringState"].getDriverMonitoringState().getIsRHD()) {
      // An alert hides the button
      offset += std::nearbyint((btn_size + UI_BORDER_SIZE) * (1 - lift / SMALL_ALERT_LIFT));
    }

    offsets = {offset};
  } else {
    animation = &s.theme->turn_signal;
    offsets = getCrossingOffsets(*animation, road_view.width());
  }

  const int y = road_view.height() - animation->height - std::nearbyint(lift);

  for (int offset : offsets) {
    int x;
    if (right) {
      x = offset - animation->width;
    } else {
      x = road_view.width() - offset;
    }

    animation->draw(p, frame, x, y, right);
  }

  return true;
}

void FrogPilotTurnSignalRenderer::reset() {
  signal.reset();
}

std::vector<int> FrogPilotTurnSignalRenderer::getCrossingOffsets(const FrogPilotAnimation &animation, int road_width) {
  const bool wide = animation.animated && animation.width >= road_width;

  double crossing_frames;
  if (animation.animated) {
    crossing_frames = animation.play_frames;
  } else {
    crossing_frames = STILL_CROSSING_TIME * UI_FREQ;
  }

  int distance = animation.width;
  if (!wide) {
    distance += road_width;
  }

  const int offset = std::nearbyint(distance * std::fmod(frame, crossing_frames) / crossing_frames);

  if (wide && frame >= crossing_frames) {
    return {offset, offset + animation.width};
  } else {
    return {offset};
  }
}

void FrogPilotTurnSignalRenderer::updateLift() {
  float target = 0;
  if (alert_size == cereal::ControlsState::AlertSize::SMALL) {
    target = SMALL_ALERT_LIFT;
  }

  if (!signal) {
    lift = target;
  }

  const float step = SMALL_ALERT_LIFT / (LIFT_TIME * UI_FREQ);

  lift += std::clamp(target - lift, -step, step);
}
