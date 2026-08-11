static uint8_t byd_get_counter(const CANPacket_t *to_push) {
  // Pedal and speed use the high nibble; cruise status uses the low nibble.
  return (GET_ADDR(to_push) == 0x32DU) ? (GET_BYTE(to_push, 6) & 0xFU) : (GET_BYTE(to_push, 6) >> 4);
}

static uint32_t byd_get_checksum(const CANPacket_t *to_push) {
  return GET_BYTE(to_push, 7);
}

static uint32_t byd_compute_checksum(const CANPacket_t *to_push) {
  uint8_t sum = 0;
  for (int i = 0; i < 7; i++) {
    sum += GET_BYTE(to_push, i);
  }
  return 0xFFU - (uint32_t)sum;
}

static void byd_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  if (bus == 0) {
    // Steering angle: 0.1 deg/LSB, signed
    if (addr == 0x11F) {
      int angle_meas_new = GET_BYTES(to_push, 0, 2);  // STEER_ANGLE_2
      angle_meas_new = to_signed(angle_meas_new, 16);
      update_sample(&angle_meas, angle_meas_new);
    }

    // Vehicle speed: 0.1 kph/LSB
    if (addr == 0x1F0) {
      uint32_t speed = GET_BYTES(to_push, 0, 2);  // WHEELSPEED_CLEAN
      vehicle_moving = speed > 0U;
      UPDATE_VEHICLE_SPEED(speed * 0.1 / 3.6);
    }

    // Brake pressed
    if (addr == 0x242) {
      brake_pressed = GET_BIT(to_push, 37U);  // BRAKE_PRESSED
    }

    // Gas pressed, not RAW_THROTTLE, which cruise opens too
    if (addr == 0x342) {
      gas_pressed = GET_BYTE(to_push, 0) > 0U;  // GAS_PEDAL
    }
  }

  // Cruise state
  if ((bus == 2) && (addr == 0x32D)) {
    // ACC_STATE: 0=OFF, 2=ACC_ON, 3=ACC_ACTIVE, 5=FORCE_ACCEL, 7=ERROR
    uint8_t acc_state = (GET_BYTE(to_push, 2) >> 3) & 0x7U;
    bool acc_on = (acc_state == 3U) || (acc_state == 5U);
    pcm_cruise_check(acc_on);
  }

  generic_rx_checks((bus == 0) && ((addr == 0x1E2) || (addr == 0x316)));
}

static bool byd_tx_hook(const CANPacket_t *to_send) {
  const SteeringLimits BYD_STEERING_LIMITS = {
    .max_angle = 3900,  // 390 deg
    .angle_deg_to_can = 10,
    .frequency = 50U,
  };

  // NOTE: based off BYD_ATTO_3 to match openpilot
  const AngleSteeringParams BYD_STEERING_PARAMS = {
    .slip_factor = -0.0006166479109059387,  // calc_slip_factor(VM)
    .steer_ratio = 14.8,
    .wheelbase = 2.72,
  };

  bool tx = true;
  int addr = GET_ADDR(to_send);

  // Steering control: 0.1 deg/LSB, signed
  if (addr == 0x1E2) {
    int desired_angle = GET_BYTES(to_send, 3, 2);  // STEER_ANGLE
    desired_angle = to_signed(desired_angle, 16);
    bool steer_req = GET_BIT(to_send, 21U);  // STEER_REQ

    if (steer_angle_cmd_checks_vm(desired_angle, steer_req, BYD_STEERING_LIMITS, BYD_STEERING_PARAMS)) {
      tx = false;
    }
  }

  // Only allow cancel (ACC_ON_BTN) while stock cruise is engaged, or button release.
  if (addr == 0x3B0) {
    bool other_buttons = GET_BIT(to_send, 3U) ||   // SET
                         GET_BIT(to_send, 4U) ||   // RES
                         GET_BIT(to_send, 6U) ||   // LKAS_ON
                         GET_BIT(to_send, 15U) ||  // DEC_DISTANCE
                         GET_BIT(to_send, 16U);    // INC_DISTANCE
    bool cancel = GET_BIT(to_send, 19U);  // ACC_ON_BTN
    tx = !other_buttons && (!cancel || cruise_engaged_prev);
  }

  return tx;
}

static int byd_fwd_hook(int bus_num, int addr) {
  int bus_fwd = -1;

  if (bus_num == 0) {
    bus_fwd = 2;
  }

  // STEERING_MODULE_ADAS, LKAS_HUD_ADAS
  if ((bus_num == 2) && (addr != 0x1E2) && (addr != 0x316)) {
    bus_fwd = 0;
  }

  return bus_fwd;
}

static safety_config byd_init(uint16_t param) {
  UNUSED(param);

  static const CanMsg BYD_TX_MSGS[] = {
    {0x1E2, 0, 8},  // STEERING_MODULE_ADAS (lateral steering command)
    {0x316, 0, 8},  // LKAS_HUD_ADAS (dash HUD)
    {0x3B0, 0, 8},  // PCM_BUTTONS (cruise cancel button spoof)
  };

  static RxCheck byd_rx_checks[] = {
    {.msg = {{0x11F, 0, 5, .frequency = 100U}, { 0 }, { 0 }}},  // STEER_MODULE_2 (steering angle)
    {.msg = {{0x1F0, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},  // WHEELSPEED_CLEAN (vehicle speed)
    {.msg = {{0x242, 0, 8, .frequency = 50U}, { 0 }, { 0 }}},  // DRIVE_STATE (brake pressed)
    {.msg = {{0x32D, 2, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},  // ACC_HUD_ADAS (cruise state)
    {.msg = {{0x342, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},  // PEDAL (gas pressed)
  };

  return BUILD_SAFETY_CFG(byd_rx_checks, BYD_TX_MSGS);
}

const safety_hooks byd_hooks = {
  .init = byd_init,
  .rx = byd_rx_hook,
  .tx = byd_tx_hook,
  .fwd = byd_fwd_hook,
  .get_counter = byd_get_counter,
  .get_checksum = byd_get_checksum,
  .compute_checksum = byd_compute_checksum,
};
