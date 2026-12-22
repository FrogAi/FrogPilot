static uint8_t psa_get_counter(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);

  uint8_t cnt = 0U;
  if (addr == 0x452) {
    cnt = GET_BYTE(to_push, 3) >> 4;
  } else if (addr == 0x38D) {
    cnt = GET_BYTE(to_push, 5) >> 4;
  } else {
  }
  return cnt;
}

static uint32_t psa_get_checksum(const CANPacket_t *to_push) {
  return GET_BYTE(to_push, 5) & 0xFU;
}

static uint8_t psa_checksum(const CANPacket_t *to_push, uint8_t chk_ini) {
  int len = GET_LEN(to_push);

  uint8_t sum = 0U;
  for (int i = 0; i < len; i++) {
    uint8_t b = GET_BYTE(to_push, i);

    if (i == 5) {
      // set checksum in low nibble to 0
      b &= 0xF0U;
    }
    sum += (b >> 4) + (b & 0xFU);
  }
  return (chk_ini - sum) & 0xFU;
}

static uint32_t psa_compute_checksum(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);

  uint8_t chksum = 0U;
  if (addr == 0x452) {
    chksum = psa_checksum(to_push, 0x4U);
  } else if (addr == 0x38D) {
    chksum = psa_checksum(to_push, 0x7U);
  } else {
  }
  return chksum;
}

static bool psa_get_quality_flag_valid(const CANPacket_t *to_push) {
  // Only HS2_DYN_ABR_38D has quality flag checks enabled
  return ((GET_BYTE(to_push, 0) << 8) | GET_BYTE(to_push, 1)) != 0xFFFFU;  // VITESSE_VEHICULE_ROUES != Invalid
}

static void psa_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  if (bus == 0)  {
    // Vehicle speed
    if (addr == 0x38D) {
      float speed = ((GET_BYTE(to_push, 0) << 8) | GET_BYTE(to_push, 1)) * 0.01;
      vehicle_moving = speed > 0.0;
      UPDATE_VEHICLE_SPEED(speed / 3.6);
    }
  }

  if (bus == 1) {
    // Cruise state
    if (addr == 0x452) {
      pcm_cruise_check(GET_BIT(to_push, 23U));  // RVV_ACC_ACTIVATION_REQ
    }
  }

  if (bus == 2) {
    // Steering angle
    if (addr == 0x305) {
      int angle_meas_new = to_signed((GET_BYTE(to_push, 0) << 8) | GET_BYTE(to_push, 1), 16);
      update_sample(&angle_meas, angle_meas_new);
    }

    // Brake pressed
    if (addr == 0x412) {
      brake_pressed = GET_BIT(to_push, 5U);  // P013_MainBrake
    }

    // Gas pressed
    if (addr == 0x56E) {
      gas_pressed = GET_BYTE(to_push, 3) > 0U;  // GAS_PEDAL
    }
  }

  // If the message openpilot sends is received on the destination bus, it's an indication
  // that the relay might be malfunctioning.
  generic_rx_checks((bus == 0) && (addr == 0x3F2));
}

static bool psa_tx_hook(const CANPacket_t *to_send) {
  const SteeringLimits PSA_STEERING_LIMITS = {
    .max_angle = 3900,
    .angle_deg_to_can = 10,
    .frequency = 20U,
  };

  // NOTE: based off the Peugeot 208 to match openpilot
  const AngleSteeringParams PSA_STEERING_PARAMS = {
    .slip_factor = -0.0006603473577153204,  // calc_slip_factor(VM)
    .steer_ratio = 17.6,
    .wheelbase = 2.54,
  };

  bool tx = true;
  int addr = GET_ADDR(to_send);

  // Steering control
  if (addr == 0x3F2) {
    // SET_ANGLE
    int desired_angle = to_signed((GET_BYTE(to_send, 6) << 6) | (GET_BYTE(to_send, 7) >> 2), 14);
    // TORQUE_FACTOR
    bool lka_active = (GET_BYTE(to_send, 5) >> 1) != 0U;

    if (steer_angle_cmd_checks_vm(desired_angle, lka_active, PSA_STEERING_LIMITS, PSA_STEERING_PARAMS)) {
      tx = false;
    }
  }

  return tx;
}

static int psa_fwd_hook(int bus, int addr) {
  int bus_fwd = -1;

  if (bus == 0) {
    bus_fwd = 2;
  }

  // LANE_KEEP_ASSIST: lateral control message
  if ((bus == 2) && (addr != 0x3F2)) {
    bus_fwd = 0;
  }

  return bus_fwd;
}

static safety_config psa_init(uint16_t param) {
  // 0x3F2 = LANE_KEEP_ASSIST
  static const CanMsg PSA_TX_MSGS[] = {{0x3F2, 0, 8}};

  static RxCheck psa_rx_checks[] = {
    {.msg = {{0x452, 1, 6, .check_checksum = true, .max_counter = 15U, .frequency = 20U}, { 0 }, { 0 }}},  // HS2_DAT_MDD_CMD_452 (cruise state)
    {.msg = {{0x38D, 0, 8, .check_checksum = true, .max_counter = 15U, .quality_flag = true, .frequency = 25U}, { 0 }, { 0 }}},  // HS2_DYN_ABR_38D (speed)
    {.msg = {{0x305, 2, 7, .frequency = 100U}, { 0 }, { 0 }}},  // STEERING_ALT (steering angle)
    {.msg = {{0x2F5, 0, 7, .frequency = 100U}, { 0 }, { 0 }}},  // STEERING (driver torque)
    {.msg = {{0x56E, 2, 6, .frequency = 10U}, {0x56E, 2, 7, .frequency = 10U}, { 0 }}},  // DRIVER (gas pedal), length varies by car
    {.msg = {{0x412, 2, 8, .frequency = 20U}, { 0 }, { 0 }}},  // Dat_BSI (brake)
  };

  UNUSED(param);
  return BUILD_SAFETY_CFG(psa_rx_checks, PSA_TX_MSGS);
}

const safety_hooks psa_hooks = {
  .init = psa_init,
  .rx = psa_rx_hook,
  .tx = psa_tx_hook,
  .fwd = psa_fwd_hook,
  .get_counter = psa_get_counter,
  .get_checksum = psa_get_checksum,
  .compute_checksum = psa_compute_checksum,
  .get_quality_flag_valid = psa_get_quality_flag_valid,
};
