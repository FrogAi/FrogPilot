#define SUBARU_STEERING_LIMITS_GENERATOR(steer_max, rate_up, rate_down)               \
  {                                                                                   \
    .max_steer = (steer_max),                                                         \
    .max_rt_delta = 940,                                                              \
    .max_rt_interval = 250000,                                                        \
    .max_rate_up = (rate_up),                                                         \
    .max_rate_down = (rate_down),                                                     \
    .driver_torque_factor = 50,                                                       \
    .driver_torque_allowance = 60,                                                    \
    .type = TorqueDriverLimited,                                                      \
    /* the EPS will temporary fault if the steering rate is too high, so we cut the   \
       the steering torque every 7 frames for 1 frame if the steering rate is high */ \
    .min_valid_request_frames = 7,                                                    \
    .max_invalid_request_frames = 1,                                                  \
    .min_valid_request_rt_interval = 144000,  /* 10% tolerance */                     \
    .has_steer_req_tolerance = true,                                                  \
  }


const SteeringLimits SUBARU_STEERING_LIMITS      = SUBARU_STEERING_LIMITS_GENERATOR(2047, 50, 70);
const SteeringLimits SUBARU_GEN2_STEERING_LIMITS = SUBARU_STEERING_LIMITS_GENERATOR(1000, 40, 40);


const LongitudinalLimits SUBARU_LONG_LIMITS = {
  .min_gas = 808,       // appears to be engine braking
  .max_gas = 3400,      // approx  2 m/s^2 when maxing cruise_rpm and cruise_throttle
  .inactive_gas = 1818, // this is zero acceleration
  .max_brake = 600,     // approx -3.5 m/s^2

  .min_transmission_rpm = 0,
  .max_transmission_rpm = 3600,
};

#define MSG_SUBARU_Brake_Status          0x13c
#define MSG_SUBARU_CruiseControl         0x240
#define MSG_SUBARU_Throttle              0x40
#define MSG_SUBARU_Steering_Torque       0x119
#define MSG_SUBARU_Steering_2            0x11a
#define MSG_SUBARU_Wheel_Speeds          0x13a

#define MSG_SUBARU_ES_LKAS               0x122
#define MSG_SUBARU_ES_LKAS_ANGLE         0x124
#define MSG_SUBARU_ES_Brake              0x220
#define MSG_SUBARU_ES_Distance           0x221
#define MSG_SUBARU_ES_Status             0x222
#define MSG_SUBARU_ES_DashStatus         0x321
#define MSG_SUBARU_ES_LKAS_State         0x322
#define MSG_SUBARU_ES_Infotainment       0x323

#define MSG_SUBARU_ES_UDS_Request        0x787

#define MSG_SUBARU_ES_HighBeamAssist     0x121
#define MSG_SUBARU_ES_STATIC_1           0x22a
#define MSG_SUBARU_ES_STATIC_2           0x325

#define SUBARU_MAIN_BUS 0
#define SUBARU_ALT_BUS  1
#define SUBARU_CAM_BUS  2

// FrogPilot variables
#define MSG_SUBARU_Brake_Pedal           0x139

#define SUBARU_COMMON_TX_MSGS(alt_bus, lkas_msg)      \
  {lkas_msg,                     SUBARU_MAIN_BUS, 8}, \
  {MSG_SUBARU_ES_Distance,       alt_bus,         8}, \
  {MSG_SUBARU_ES_DashStatus,     SUBARU_MAIN_BUS, 8}, \
  {MSG_SUBARU_ES_LKAS_State,     SUBARU_MAIN_BUS, 8}, \
  {MSG_SUBARU_ES_Infotainment,   SUBARU_MAIN_BUS, 8}, \

#define SUBARU_COMMON_LONG_TX_MSGS(alt_bus)           \
  {MSG_SUBARU_ES_Brake,          alt_bus,         8}, \
  {MSG_SUBARU_ES_Status,         alt_bus,         8}, \

#define SUBARU_GEN2_LONG_ADDITIONAL_TX_MSGS()         \
  {MSG_SUBARU_ES_UDS_Request,    SUBARU_CAM_BUS,  8}, \
  {MSG_SUBARU_ES_HighBeamAssist, SUBARU_MAIN_BUS, 8}, \
  {MSG_SUBARU_ES_STATIC_1,       SUBARU_MAIN_BUS, 8}, \
  {MSG_SUBARU_ES_STATIC_2,       SUBARU_MAIN_BUS, 8}, \

#define SUBARU_COMMON_RX_CHECKS(alt_bus, cruise_msg)                                                                                                \
  {.msg = {{MSG_SUBARU_Throttle,        SUBARU_MAIN_BUS, 8, .check_checksum = true, .max_counter = 15U, .frequency = 100U}, { 0 }, { 0 }}}, \
  {.msg = {{MSG_SUBARU_Steering_Torque, SUBARU_MAIN_BUS, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}}, \
  {.msg = {{MSG_SUBARU_Wheel_Speeds,    alt_bus,         8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}}, \
  {.msg = {{MSG_SUBARU_Brake_Status,    alt_bus,         8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}}, \
  {.msg = {{cruise_msg,                 alt_bus,         8, .check_checksum = true, .max_counter = 15U, .frequency = 20U}, { 0 }, { 0 }}}, \

const CanMsg SUBARU_TX_MSGS[] = {
  SUBARU_COMMON_TX_MSGS(SUBARU_MAIN_BUS, MSG_SUBARU_ES_LKAS)
};

const CanMsg SUBARU_LONG_TX_MSGS[] = {
  SUBARU_COMMON_TX_MSGS(SUBARU_MAIN_BUS, MSG_SUBARU_ES_LKAS)
  SUBARU_COMMON_LONG_TX_MSGS(SUBARU_MAIN_BUS)
};

const CanMsg SUBARU_GEN2_TX_MSGS[] = {
  SUBARU_COMMON_TX_MSGS(SUBARU_ALT_BUS, MSG_SUBARU_ES_LKAS)
};

const CanMsg SUBARU_GEN2_LONG_TX_MSGS[] = {
  SUBARU_COMMON_TX_MSGS(SUBARU_ALT_BUS, MSG_SUBARU_ES_LKAS)
  SUBARU_COMMON_LONG_TX_MSGS(SUBARU_ALT_BUS)
  SUBARU_GEN2_LONG_ADDITIONAL_TX_MSGS()
};

const CanMsg SUBARU_LKAS_ANGLE_GEN2_TX_MSGS[] = {
  SUBARU_COMMON_TX_MSGS(SUBARU_ALT_BUS, MSG_SUBARU_ES_LKAS_ANGLE)
};

// FrogPilot variables
const CanMsg SUBARU_SNG_TX_MSGS[] = {
  SUBARU_COMMON_TX_MSGS(SUBARU_MAIN_BUS, MSG_SUBARU_ES_LKAS)
  {MSG_SUBARU_Brake_Pedal, SUBARU_CAM_BUS, 8},
};

RxCheck subaru_rx_checks[] = {
  SUBARU_COMMON_RX_CHECKS(SUBARU_MAIN_BUS, MSG_SUBARU_CruiseControl)
};

RxCheck subaru_gen2_rx_checks[] = {
  SUBARU_COMMON_RX_CHECKS(SUBARU_ALT_BUS, MSG_SUBARU_CruiseControl)
};

RxCheck subaru_lkas_angle_gen2_rx_checks[] = {
  SUBARU_COMMON_RX_CHECKS(SUBARU_ALT_BUS, MSG_SUBARU_ES_Status)
  {.msg = {{MSG_SUBARU_Steering_2, SUBARU_MAIN_BUS, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},
};

// FrogPilot variables
RxCheck subaru_sng_rx_checks[] = {
  SUBARU_COMMON_RX_CHECKS(SUBARU_MAIN_BUS, MSG_SUBARU_CruiseControl)
  {.msg = {{MSG_SUBARU_Brake_Pedal, SUBARU_MAIN_BUS, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},
};


const uint16_t SUBARU_PARAM_GEN2 = 1;
const uint16_t SUBARU_PARAM_LONGITUDINAL = 2;
const uint16_t SUBARU_PARAM_LKAS_ANGLE = 4;

// FrogPilot variables
const uint16_t SUBARU_PARAM_RAISED_TORQUE = 8;
const uint16_t SUBARU_PARAM_SNG = 16;

bool subaru_gen2 = false;
bool subaru_longitudinal = false;
bool subaru_lkas_angle = false;

// FrogPilot variables
bool subaru_block_brake_pedal = false;
bool subaru_raised_torque = false;
bool subaru_sng = false;

uint8_t subaru_next_counter = 0U;

uint32_t subaru_brakes = 0U;


static uint32_t subaru_get_checksum(const CANPacket_t *to_push) {
  return (uint8_t)GET_BYTE(to_push, 0);
}

static uint8_t subaru_get_counter(const CANPacket_t *to_push) {
  return (uint8_t)(GET_BYTE(to_push, 1) & 0xFU);
}

static uint32_t subaru_compute_checksum(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);
  int len = GET_LEN(to_push);
  uint8_t checksum = (uint8_t)(addr) + (uint8_t)((unsigned int)(addr) >> 8U);
  for (int i = 1; i < len; i++) {
    checksum += (uint8_t)GET_BYTE(to_push, i);
  }
  return checksum;
}

// FrogPilot variables
static uint32_t subaru_get_brakes(const CANPacket_t *msg) {
  // Signals: Brake_Pedal.Brake_Lights, Brake_Pedal.Brake_Pedal
  return GET_BYTES(msg, 4, 2) & 0xFFF4U;
}

static void subaru_rx_hook(const CANPacket_t *to_push) {
  const int bus = GET_BUS(to_push);
  const int alt_main_bus = subaru_gen2 ? SUBARU_ALT_BUS : SUBARU_MAIN_BUS;

  int addr = GET_ADDR(to_push);
  if ((addr == MSG_SUBARU_Steering_Torque) && (bus == SUBARU_MAIN_BUS)) {
    int torque_driver_new;
    torque_driver_new = ((GET_BYTES(to_push, 0, 4) >> 16) & 0x7FFU);
    torque_driver_new = -1 * to_signed(torque_driver_new, 11);
    update_sample(&torque_driver, torque_driver_new);
  }

  if (subaru_lkas_angle && (addr == MSG_SUBARU_Steering_2) && (bus == SUBARU_MAIN_BUS)) {
    int angle_meas_new = (GET_BYTES(to_push, 3, 3) & 0x1FFFFU);
    angle_meas_new = -1 * to_signed(angle_meas_new, 17);
    update_sample(&angle_meas, angle_meas_new);
  }

  // enter controls on rising edge of ACC, exit controls on ACC off
  if (subaru_lkas_angle && (addr == MSG_SUBARU_ES_Status) && (bus == alt_main_bus)) {
    bool cruise_engaged = GET_BIT(to_push, 29U);
    pcm_cruise_check(cruise_engaged);
  }
  if (!subaru_lkas_angle && (addr == MSG_SUBARU_CruiseControl) && (bus == alt_main_bus)) {
    bool cruise_engaged = GET_BIT(to_push, 41U);
    pcm_cruise_check(cruise_engaged);
  }

  // update vehicle moving with any non-zero wheel speed
  if ((addr == MSG_SUBARU_Wheel_Speeds) && (bus == alt_main_bus)) {
    uint32_t fr = (GET_BYTES(to_push, 1, 3) >> 4) & 0x1FFFU;
    uint32_t rr = (GET_BYTES(to_push, 3, 3) >> 1) & 0x1FFFU;
    uint32_t rl = (GET_BYTES(to_push, 4, 3) >> 6) & 0x1FFFU;
    uint32_t fl = (GET_BYTES(to_push, 6, 2) >> 3) & 0x1FFFU;

    vehicle_moving = (fr > 0U) || (rr > 0U) || (rl > 0U) || (fl > 0U);

    UPDATE_VEHICLE_SPEED((fr + rr + rl + fl) / 4.0 * 0.057 / 3.6);
  }

  if ((addr == MSG_SUBARU_Brake_Status) && (bus == alt_main_bus)) {
    brake_pressed = GET_BIT(to_push, 62U);
  }

  if ((addr == MSG_SUBARU_Throttle) && (bus == SUBARU_MAIN_BUS)) {
    gas_pressed = GET_BYTE(to_push, 4) != 0U;
  }

  bool stock_ecu_detected = (addr == MSG_SUBARU_ES_LKAS);
  if (subaru_lkas_angle) {
    stock_ecu_detected = ((addr == MSG_SUBARU_ES_LKAS_ANGLE) ||
                          (addr == MSG_SUBARU_ES_DashStatus) ||
                          (addr == MSG_SUBARU_ES_LKAS_State) ||
                          (addr == MSG_SUBARU_ES_Infotainment));
  }

  // FrogPilot variables
  if ((addr == MSG_SUBARU_Brake_Pedal) && (bus == SUBARU_MAIN_BUS)) {
    subaru_brakes = subaru_get_brakes(to_push);
    subaru_next_counter = (subaru_get_counter(to_push) + 1U) % 16U;
  }

  const bool car_msg_on_cam_bus = (addr == MSG_SUBARU_Brake_Pedal) && (bus == SUBARU_CAM_BUS) && subaru_sng;

  generic_rx_checks((stock_ecu_detected && (bus == SUBARU_MAIN_BUS)) || car_msg_on_cam_bus);
}

static bool subaru_tx_hook(const CANPacket_t *to_send) {
  bool tx = true;
  int addr = GET_ADDR(to_send);
  bool violation = false;

  // angle steer cmd checks
  if (addr == MSG_SUBARU_ES_LKAS_ANGLE) {
    const SteeringLimits SUBARU_ANGLE_STEERING_LIMITS = {
      .max_angle = 45000,
      .angle_deg_to_can = 100,
      .frequency = 50U,
    };

    // NOTE: based off the Crosstrek 2024-2026
    // referenced also at get_safety_CP() in carcontroller.py
    const AngleSteeringParams SUBARU_STEERING_PARAMS = {
      .slip_factor = -0.0006281955319491566,  // calc_slip_factor(VM)
      .steer_ratio = 13.,
      .wheelbase = 2.67,
    };

    int desired_angle = (GET_BYTES(to_send, 5, 3) & 0x1FFFFU);
    desired_angle = -1 * to_signed(desired_angle, 17);

    bool lkas_request = GET_BIT(to_send, 12U);

    violation |= steer_angle_cmd_checks_vm(desired_angle, lkas_request, SUBARU_ANGLE_STEERING_LIMITS, SUBARU_STEERING_PARAMS);
  }

  // torque steer cmd checks
  if (addr == MSG_SUBARU_ES_LKAS) {
    int desired_torque = ((GET_BYTES(to_send, 0, 4) >> 16) & 0x1FFFU);
    desired_torque = -1 * to_signed(desired_torque, 13);

    bool steer_req = GET_BIT(to_send, 29U);

    const SteeringLimits limits = subaru_gen2 ? SUBARU_GEN2_STEERING_LIMITS : SUBARU_STEERING_LIMITS;

    // FrogPilot variables
    if (subaru_raised_torque) {
      const SteeringLimits SUBARU_GEN2_RAISED_STEERING_LIMITS = SUBARU_STEERING_LIMITS_GENERATOR(1500, 35, 50);
      const SteeringLimits SUBARU_RAISED_STEERING_LIMITS      = SUBARU_STEERING_LIMITS_GENERATOR(3071, 50, 70);

      const SteeringLimits raised_limits = subaru_gen2 ? SUBARU_GEN2_RAISED_STEERING_LIMITS : SUBARU_RAISED_STEERING_LIMITS;
      violation |= steer_torque_cmd_checks(desired_torque, steer_req, raised_limits);
    } else {
      violation |= steer_torque_cmd_checks(desired_torque, steer_req, limits);
    }
  }

  // check es_brake brake_pressure limits
  if (addr == MSG_SUBARU_ES_Brake) {
    int es_brake_pressure = GET_BYTES(to_send, 2, 2);
    violation |= longitudinal_brake_checks(es_brake_pressure, SUBARU_LONG_LIMITS);
  }

  // check es_distance cruise_throttle limits
  if (addr == MSG_SUBARU_ES_Distance) {
    int cruise_throttle = (GET_BYTES(to_send, 2, 2) & 0x1FFFU);
    bool cruise_cancel = GET_BIT(to_send, 56U);

    if (subaru_longitudinal) {
      violation |= longitudinal_gas_checks(cruise_throttle, SUBARU_LONG_LIMITS);
    } else {
      // If openpilot is not controlling long, only allow ES_Distance for cruise cancel requests,
      // (when Cruise_Cancel is true, and Cruise_Throttle is inactive)
      violation |= (cruise_throttle != SUBARU_LONG_LIMITS.inactive_gas);
      violation |= (!cruise_cancel);
    }
  }

  // check es_status transmission_rpm limits
  if (addr == MSG_SUBARU_ES_Status) {
    int transmission_rpm = (GET_BYTES(to_send, 2, 2) & 0x1FFFU);
    violation |= longitudinal_transmission_rpm_checks(transmission_rpm, SUBARU_LONG_LIMITS);
  }

  if (addr == MSG_SUBARU_ES_UDS_Request) {
    // tester present ('\x02\x3E\x80\x00\x00\x00\x00\x00') is allowed for gen2 longitudinal to keep eyesight disabled
    bool is_tester_present = (GET_BYTES(to_send, 0, 4) == 0x00803E02U) && (GET_BYTES(to_send, 4, 4) == 0x0U);

    // reading ES button data by identifier (b'\x03\x22\x11\x30\x00\x00\x00\x00') is also allowed (DID 0x1130)
    bool is_button_rdbi = (GET_BYTES(to_send, 0, 4) == 0x30112203U) && (GET_BYTES(to_send, 4, 4) == 0x0U);

    violation |= !(is_tester_present || is_button_rdbi);
  }

  if (violation){
    tx = false;
  }

  // FrogPilot variables
  const int bus = GET_BUS(to_send);

  // this hook also runs for messages the TX list refuses, and those can't take the place of the car's
  if ((addr == MSG_SUBARU_Brake_Pedal) && (bus == SUBARU_CAM_BUS) && (GET_LEN(to_send) == 8U) && subaru_sng) {
    // a late copy is refused, since the camera already has the car's own message
    const bool in_time = subaru_get_counter(to_send) == subaru_next_counter;
    const bool same_brakes = subaru_get_brakes(to_send) == subaru_brakes;

    const uint32_t speed = GET_BYTES(to_send, 2, 2) & 0xFFFU;

    tx = in_time && controls_allowed && !vehicle_moving && same_brakes && (speed == 53U);  // 53 is 3 km/h

    // the copy takes the place of the car's next message
    if (tx) {
      subaru_block_brake_pedal = true;
    }
  }

  return tx;
}

static int subaru_fwd_hook(int bus_num, int addr) {
  int bus_fwd = -1;

  if (bus_num == SUBARU_MAIN_BUS) {
    bus_fwd = SUBARU_CAM_BUS;  // to the eyesight camera
  }

  if (bus_num == SUBARU_CAM_BUS) {
    // Global platform
    const int lkas_msg = subaru_lkas_angle ? MSG_SUBARU_ES_LKAS_ANGLE : MSG_SUBARU_ES_LKAS;
    bool block_lkas = ((addr == lkas_msg) ||
                       (addr == MSG_SUBARU_ES_DashStatus) ||
                       (addr == MSG_SUBARU_ES_LKAS_State) ||
                       (addr == MSG_SUBARU_ES_Infotainment));

    bool block_long = ((addr == MSG_SUBARU_ES_Brake) ||
                       (addr == MSG_SUBARU_ES_Distance) ||
                       (addr == MSG_SUBARU_ES_Status));

    bool block_msg = block_lkas || (subaru_longitudinal && block_long);
    if (!block_msg) {
      bus_fwd = SUBARU_MAIN_BUS;  // Main CAN
    }
  }

  // FrogPilot variables
  if ((addr == MSG_SUBARU_Brake_Pedal) && (bus_num == SUBARU_MAIN_BUS) && subaru_block_brake_pedal) {
    bus_fwd = -1;
    subaru_block_brake_pedal = false;
  }

  return bus_fwd;
}

static safety_config subaru_init(uint16_t param) {
  subaru_gen2 = GET_FLAG(param, SUBARU_PARAM_GEN2);

#ifdef ALLOW_DEBUG
  // TODO: gen1 (Forester 2022) angle LKAS, no route on this safety mode yet
  subaru_lkas_angle = GET_FLAG(param, SUBARU_PARAM_LKAS_ANGLE) && subaru_gen2;
  subaru_longitudinal = GET_FLAG(param, SUBARU_PARAM_LONGITUDINAL) && !subaru_lkas_angle;
#endif

  safety_config ret;
  if (subaru_lkas_angle) {
    ret = BUILD_SAFETY_CFG(subaru_lkas_angle_gen2_rx_checks, SUBARU_LKAS_ANGLE_GEN2_TX_MSGS);
  } else if (subaru_gen2) {
    ret = subaru_longitudinal ? BUILD_SAFETY_CFG(subaru_gen2_rx_checks, SUBARU_GEN2_LONG_TX_MSGS) : \
                                BUILD_SAFETY_CFG(subaru_gen2_rx_checks, SUBARU_GEN2_TX_MSGS);
  } else {
    ret = subaru_longitudinal ? BUILD_SAFETY_CFG(subaru_rx_checks, SUBARU_LONG_TX_MSGS) : \
                                BUILD_SAFETY_CFG(subaru_rx_checks, SUBARU_TX_MSGS);
  }

  // FrogPilot variables
  subaru_block_brake_pedal = false;

  subaru_raised_torque = GET_FLAG(param, SUBARU_PARAM_RAISED_TORQUE);
  subaru_sng = GET_FLAG(param, SUBARU_PARAM_SNG) && !GET_FLAG(param, SUBARU_PARAM_LONGITUDINAL) && !subaru_gen2;

  subaru_next_counter = 0U;

  subaru_brakes = 0U;

  if (subaru_sng) {
    ret = BUILD_SAFETY_CFG(subaru_sng_rx_checks, SUBARU_SNG_TX_MSGS);
  }

  return ret;
}

const safety_hooks subaru_hooks = {
  .init = subaru_init,
  .rx = subaru_rx_hook,
  .tx = subaru_tx_hook,
  .fwd = subaru_fwd_hook,
  .get_counter = subaru_get_counter,
  .get_checksum = subaru_get_checksum,
  .compute_checksum = subaru_compute_checksum,
};
