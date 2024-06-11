#include "catch2/catch.hpp"

#include "selfdrive/ui/qt/onroad/alerts.h"
#include "selfdrive/ui/qt/onroad/buttons.h"
#include "selfdrive/ui/qt/onroad/onroad_home.h"
#include "selfdrive/ui/ui.h"

FirstOrderFilter Device::*brightness_member();

// An explicit instantiation may name a private member, which lets the test read the brightness the screen is set to
template <FirstOrderFilter Device::*member>
struct BrightnessAccess {
  friend FirstOrderFilter Device::*brightness_member() {
    return member;
  }
};

template struct BrightnessAccess<&Device::brightness_filter>;

struct AlertsWidget : OnroadAlerts {
  using OnroadAlerts::getAlert;
};

// Puts the camera's image straight on the screen, and gives back the scene the test drew over
struct Road {
  Road() {
    s->car_space_transform.reset();
    s->fb_h = 1208;
    s->fb_w = 1928;

    // Stock's windows connect to this without a context object, so the windows earlier cases destroyed stay connected
    QObject::disconnect(s, &UIState::offroadTransition, nullptr, nullptr);

    // A new publisher drops the readers an earlier test left, and they only come back when they next read
    QMetaObject::invokeMethod(s, "update");
  }

  ~Road() {
    s->scene = scene;
  }

  // The road drifts one meter to the side in every ten, `camera_height` below the camera. The model gives its lines that height, and the path none
  void draw(const std::vector<float> &calibrated_height, float camera_height, float lead_distance) {
    float level[] = {0, 0, 0};

    MessageBuilder calibration_msg;
    cereal::LiveCalibrationData::Builder calibration = calibration_msg.initEvent().initLiveCalibration();
    calibration.setHeight(kj::ArrayPtr<const float>(calibrated_height.data(), calibrated_height.size()));
    calibration.setRpyCalib(level);
    calibration.setWideFromDeviceEuler(level);
    pm.send("liveCalibration", calibration_msg);

    MessageBuilder radar_msg;
    cereal::RadarState::LeadData::Builder lead = radar_msg.initEvent().initRadarState().initLeadOne();
    lead.setDRel(lead_distance);
    lead.setStatus(true);
    pm.send("radarState", radar_msg);

    QMetaObject::invokeMethod(s, "update");

    MessageBuilder model_msg;
    cereal::ModelDataV2::Builder model = model_msg.initEvent().initModelV2();
    model.initLaneLineProbs(4);
    model.initRoadEdgeStds(2);
    set_line(model.initPosition(), 0);

    for (cereal::XYZTData::Builder lane_line : model.initLaneLines(4)) {
      set_line(lane_line, camera_height);
    }

    for (cereal::XYZTData::Builder road_edge : model.initRoadEdges(2)) {
      set_line(road_edge, camera_height);
    }

    MessageBuilder plan_msg;
    cereal::UiPlan::Builder plan = plan_msg.initEvent().initUiPlan();

    update_model(s, model.asReader(), plan.asReader());
    update_leads(s, radar_msg.getRoot<cereal::Event>().getRadarState().asReader(), model.getPosition().asReader());
  }

  void set_line(cereal::XYZTData::Builder line, float height) {
    capnp::List<float>::Builder x = line.initX(11);
    capnp::List<float>::Builder y = line.initY(11);
    capnp::List<float>::Builder z = line.initZ(11);

    for (int i = 0; i < x.size(); i++) {
      x.set(i, 10 * i);
      y.set(i, i);
      z.set(i, height);
    }
  }

  PubMaster pm{{"liveCalibration", "radarState"}};

  UIState *s = uiState();
  UIScene scene = s->scene;
};

// A line's right side runs from far to near, and then its left side from near to far
QPointF far_end(const QPolygonF &line) {
  return (line.first() + line.last()) / 2;
}

void save_car(const std::string &key) {
  MessageBuilder msg;
  msg.initRoot<cereal::CarParams>().setOpenpilotLongitudinalControl(true);

  kj::ArrayPtr<capnp::byte> bytes = msg.toBytes();
  Params().put(key, std::string(bytes.begin(), bytes.end()));
}

float settled_brightness(float light_sensor) {
  UIState *s = uiState();
  UIScene scene = s->scene;

  s->scene.light_sensor = light_sensor;
  s->scene.started = true;

  Device screen;
  for (int i = 0; i < 60 * UI_FREQ; i++) {
    screen.update(*s);
  }

  s->scene = scene;

  return std::nearbyint((screen.*brightness_member()).x());
}

TEST_CASE("Device: brightness") {
  REQUIRE(settled_brightness(-1) == BACKLIGHT_OFFROAD);
  REQUIRE(settled_brightness(0) == 10);
  REQUIRE(settled_brightness(100) == 100);
}

TEST_CASE("ExperimentalButton: before carParams arrives") {
  Params params;
  params.remove("CarParamsPersistent");
  params.putBool("ExperimentalMode", false);
  params.putBool("ExperimentalModeConfirmed", true);

  ExperimentalButton button;
  button.click();

  REQUIRE_FALSE(params.getBool("ExperimentalMode"));

  save_car("CarParamsPersistent");
  button.click();

  REQUIRE(params.getBool("ExperimentalMode"));

  for (const std::string &key : {"CarParamsPersistent", "ExperimentalMode", "ExperimentalModeConfirmed"}) {
    params.remove(key);
  }
}

TEST_CASE("OnroadAlerts: controls haven't started") {
  const uint64_t started_frame = 1;

  AlertsWidget alerts;

  SubMaster sm({"controlsState"});
  sm.frame = started_frame + 10 * UI_FREQ;

  REQUIRE(alerts.getAlert(sm, started_frame).type.isEmpty());

  sm.frame += 1;

  REQUIRE(alerts.getAlert(sm, started_frame).type == "controlsWaiting");
}

TEST_CASE("OnroadWindow: too slow to steer") {
  UIState s;
  s.scene.started = true;
  s.status = STATUS_ENGAGED;

  OnroadWindow window;
  window.findChild<CameraWidget *>()->hide();

  for (const auto &[min_steer_speed, steering_available, v_ego, status] : std::vector<std::tuple<float, bool, float, UIStatus>>{
         {3.0, true, 3.0, STATUS_OVERRIDE}, {3.0, true, 3.1, STATUS_ENGAGED}, {0.4, true, 0.0, STATUS_ENGAGED}, {0.0, false, 3.9, STATUS_OVERRIDE}}) {
    MessageBuilder car_params_msg, car_state_msg, realfast_car_state_msg;
    car_params_msg.initEvent().initCarParams().setMinSteerSpeed(min_steer_speed);
    car_state_msg.initEvent().initCarState().setVEgo(v_ego);
    realfast_car_state_msg.initEvent().initRealfastCarState().setSteeringAvailable(steering_available);
    s.sm->update_msgs(0, {{"carParams", car_params_msg.getRoot<cereal::Event>().asReader()}, {"carState", car_state_msg.getRoot<cereal::Event>().asReader()},
                          {"realfastCarState", realfast_car_state_msg.getRoot<cereal::Event>().asReader()}});

    QMetaObject::invokeMethod(&window, "updateState", Q_ARG(UIState, s));

    QImage corner(1, 1, QImage::Format_RGB32);
    window.render(&corner, QPoint(), QRegion(), QWidget::RenderFlags());

    CAPTURE(min_steer_speed, steering_available, v_ego);
    REQUIRE(corner.pixel(0, 0) == bg_colors[status].rgb());
  }
}

TEST_CASE("ui_update_params: before carParams arrives") {
  UIState *s = uiState();
  UIScene scene = s->scene;

  s->scene.longitudinal_control = false;
  save_car("CarParams");

  ui_update_params(s);

  REQUIRE(s->scene.longitudinal_control);

  Params().remove("CarParams");

  s->scene = scene;
}

TEST_CASE("update_model: camera height") {
  Road road;

  for (const auto &[calibrated_height, camera_height] : std::vector<std::pair<std::vector<float>, float>>{{{}, 1.22}, {{2.0}, 2.0}}) {
    road.draw(calibrated_height, camera_height, MAX_DRAW_DISTANCE);

    float road_y = far_end(road.s->scene.lane_line_vertices[0]).y();

    CAPTURE(camera_height);
    REQUIRE(far_end(road.s->scene.track_vertices).y() == Approx(road_y));
    REQUIRE(road.s->scene.lead_vertices[0].y() == Approx(road_y));
  }
}

TEST_CASE("update_model: path end") {
  Road road;

  std::vector<QPointF> ends;
  for (float lead_distance : {18, 19}) {
    road.draw({1.22}, 1.22, lead_distance);

    ends.push_back(far_end(road.s->scene.track_vertices));
  }

  REQUIRE(ends[0].y() > ends[1].y());
  REQUIRE(ends[0].x() == Approx(ends[1].x()));
}
