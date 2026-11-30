static bool tesla_hw1 = false;
static bool tesla_longitudinal = false;
static bool tesla_stock_aeb = false;

// Only rising edges while controls are not allowed are considered for these systems:
// TODO: Only LKAS (non-emergency) is currently supported since we've only seen it
static bool tesla_stock_lkas = false;
static bool tesla_stock_lkas_prev = false;

// Only Summon is currently supported due to Autopark not setting Autopark state properly
static bool tesla_autopark = false;
static bool tesla_autopark_prev = false;

static uint8_t tesla_get_counter(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);

  // default: 0x257, 0x118, 0x145, 0x286, 0x311
  // Signal: DI_speedCounter, DI_systemStatusCounter, ESP_statusCounter, DI_locStatusCounter, UI_warningCounter
  uint8_t cnt = GET_BYTE(to_push, 1) & 0x0FU;
  if (addr == 0x2b9) {
    // Signal: DAS_controlCounter
    cnt = GET_BYTE(to_push, 6) >> 5;
  }
  if (addr == 0x488) {
    // Signal: DAS_steeringControlCounter
    cnt = GET_BYTE(to_push, 2) & 0x0FU;
  }
  if (addr == 0x155) {
    // Signal: ESP_wheelRotationCounter
    cnt = GET_BYTE(to_push, 6) >> 4;
  }
  if (addr == 0x370) {
    // Signal: EPAS3S_sysStatusCounter
    cnt = GET_BYTE(to_push, 6) & 0x0FU;
  }
  if (tesla_hw1) {
    // these are other messages on HW1. its 0x2b9, 0x370, and 0x488 are as above
    if (addr == 0x108) {
      // Signal: DI_torque1Counter
      cnt = GET_BYTE(to_push, 1) >> 5;
    }
    if (addr == 0x118) {
      // Signal: DI_torque2Counter
      cnt = GET_BYTE(to_push, 4) & 0x0FU;
    }
    if (addr == 0x155) {
      // Signal: ESP_BCounter
      cnt = (GET_BYTE(to_push, 7) >> 3) & 0x0FU;
    }
    if (addr == 0x368) {
      // Signal: DI_stateCounter
      cnt = GET_BYTE(to_push, 5) >> 4;
    }
  }
  return cnt;
}

static int tesla_get_checksum_byte(const int addr) {
  // default: 0x257, 0x118, 0x145, 0x286, 0x311
  // Signal: DI_speedChecksum, DI_systemStatusChecksum, ESP_statusChecksum, DI_locStatusChecksum, UI_warningChecksum
  int checksum_byte = 0;
  if ((addr == 0x370) || (addr == 0x2b9) || (addr == 0x155)) {
    // Signal: EPAS3S_sysStatusChecksum, DAS_controlChecksum, ESP_wheelRotationChecksum
    checksum_byte = 7;
  }
  if (addr == 0x488) {
    // Signal: DAS_steeringControlChecksum
    checksum_byte = 3;
  }
  if (tesla_hw1) {
    if ((addr == 0x108) || (addr == 0x368)) {
      // Signal: DI_torque1Checksum, DI_stateChecksum
      checksum_byte = 7;
    }
    if (addr == 0x118) {
      // Signal: DI_torque2Checksum
      checksum_byte = 5;
    }
    if (addr == 0x155) {
      // Signal: ESP_BChecksum
      checksum_byte = 4;
    }
  }
  return checksum_byte;
}

static uint32_t tesla_get_checksum(const CANPacket_t *to_push) {
  return GET_BYTE(to_push, tesla_get_checksum_byte(GET_ADDR(to_push)));
}

static uint32_t tesla_compute_checksum(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);
  int len = GET_LEN(to_push);
  int checksum_byte = tesla_get_checksum_byte(addr);

  uint8_t chksum = (uint8_t)(addr) + (uint8_t)((unsigned int)(addr) >> 8U);
  for (int i = 0; i < len; i++) {
    if (i != checksum_byte) {
      chksum += GET_BYTE(to_push, i);
    }
  }
  if (tesla_hw1) {
    if ((addr == 0x108) || (addr == 0x118)) {
      chksum += 0xFEU;  // DI_torque1 and DI_torque2 add this
    }
    if (addr == 0x155) {
      // ESP_B's only covers ESP_vehicleSpeed, ESP_vehicleSpeedQF, and ESP_BCounter
      uint32_t counter = (GET_BYTE(to_push, 7) >> 3) & 0x0FU;
      uint32_t speed_qf = GET_BYTE(to_push, 7) & 0x03U;
      uint32_t group_sum = (uint32_t)GET_BYTE(to_push, 5) + (uint32_t)GET_BYTE(to_push, 6) + (counter << 4) + (speed_qf << 2);
      chksum = (uint8_t)(~group_sum & 0xFFU);
    }
    if (addr == 0x368) {
      chksum += 0xEDU;  // DI_state adds this
    }
  }
  return chksum;
}

static bool tesla_get_quality_flag_valid(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);

  bool valid = false;
  if (addr == 0x155) {
    valid = GET_BIT(to_push, 40U);  // ESP_wheelSpeedsQF
  }
  if (addr == 0x145) {
    int user_brake_status = (GET_BYTE(to_push, 3) >> 5) & 0x03U;
    valid = (user_brake_status != 0) && (user_brake_status != 3);  // ESP_driverBrakeApply=NotInit_orOff, Faulty_SNA
  }
  if (addr == 0x20a) {
    int driver_brake_status = (GET_BYTE(to_push, 0) >> 2) & 0x03U;
    valid = (driver_brake_status == 1) || (driver_brake_status == 2);  // HW1 driverBrakeStatus=NOT_APPLIED, APPLIED
  }
  return valid;
}

// latch a stock feature on its rising edge, unless it starts while engaged
static void tesla_latch_rising_edge(bool now, bool *prev, bool *latched, bool engaged) {
  if (now && !*prev && !engaged) {
    *latched = true;
  }
  if (!now) {
    *latched = false;
  }
  *prev = now;
}

static void tesla_hw1_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  if (bus == 0) {
    // Gas pressed (DI_torque1)
    if (addr == 0x108) {
      gas_pressed = GET_BYTE(to_push, 6) != 0U;  // DI_pedalPos
    }

    // Vehicle speed (DI_torque2)
    if (addr == 0x118) {
      // Vehicle speed: ((val * 0.05) - 25) MPH, negative in reverse
      int raw_speed = ((GET_BYTE(to_push, 3) & 0x0FU) << 8) | GET_BYTE(to_push, 2);
      float speed = (((float)raw_speed * 0.05f) - 25.f) * 0.44704f;
      UPDATE_VEHICLE_SPEED(ABS(speed));
      vehicle_moving = raw_speed != 500;  // 0 MPH
    }

    // 2nd vehicle speed (ESP_B)
    if (addr == 0x155) {
      // Vehicle speed: val * 0.01 kph
      float esp_speed = ((GET_BYTE(to_push, 5) << 8) | GET_BYTE(to_push, 6)) * 0.01 / 3.6;
      speed_mismatch_check(esp_speed);
    }

    // Brake pressed (BrakeMessage). DI_torque2's DI_brakePedal is also set when the car brakes for openpilot
    if (addr == 0x20a) {
      brake_pressed = ((GET_BYTE(to_push, 0) >> 2) & 0x03U) == 2U;  // driverBrakeStatus
    }

    // Cruise state (DI_state)
    if (addr == 0x368) {
      int cruise_state = GET_BYTE(to_push, 1) >> 4;
      bool cruise_engaged = (cruise_state == 2) ||  // ENABLED
                            (cruise_state == 3) ||  // STANDSTILL
                            (cruise_state == 4) ||  // OVERRIDE
                            (cruise_state == 6) ||  // PRE_FAULT
                            (cruise_state == 7);    // PRE_CANCEL
      cruise_engaged = cruise_engaged && !tesla_autopark;

      pcm_cruise_check(cruise_engaged);
    }
  }

  // Autopark/Summon state, which the camera commands (DAS_control)
  if ((bus == 2) && (addr == 0x2b9)) {
    // every parking state: APC_BACKWARD, APC_FORWARD, APC_COMPLETE, APC_ABORT, APC_PAUSE, APC_UNPARK_COMPLETE, and APC_SELFPARK_START
    int acc_state = GET_BYTE(to_push, 1) >> 4;  // DAS_accState
    bool tesla_autopark_now = (acc_state >= 5) && (acc_state <= 11);

    tesla_latch_rising_edge(tesla_autopark_now, &tesla_autopark_prev, &tesla_autopark, cruise_engaged_prev);
  }
}

static void tesla_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  if (tesla_hw1) {
    tesla_hw1_rx_hook(to_push);
  }

  if (bus == 0) {
    // Steering angle: (0.1 * val) - 819.2 in deg.
    if (addr == 0x370) {
      // Store it 1/10 deg to match steering request
      const int angle_meas_new = (((GET_BYTE(to_push, 4) & 0x3FU) << 8) | GET_BYTE(to_push, 5)) - 8192U;
      update_sample(&angle_meas, angle_meas_new);

      const int hands_on_level = GET_BYTE(to_push, 4) >> 6;  // EPAS3S_handsOnLevel
      const int eac_status = GET_BYTE(to_push, 6) >> 5;  // EPAS3S_eacStatus
      const int eac_error_code = GET_BYTE(to_push, 2) >> 4;  // EPAS3S_eacErrorCode

      // Disengage on normal user override, or if high angle rate fault from user overriding extremely quickly
      steering_disengage = (hands_on_level >= 3) || ((eac_status == 0) && (eac_error_code == 9));
    }
  }

  if ((bus == 0) && !tesla_hw1) {
    // Vehicle speed (DI_speed)
    if (addr == 0x257) {
      // Vehicle speed: ((val * 0.08) - 40) / MS_TO_KPH
      float speed = ((((GET_BYTE(to_push, 2) << 4) | (GET_BYTE(to_push, 1) >> 4)) * 0.08) - 40.) / 3.6;
      UPDATE_VEHICLE_SPEED(speed);
    }

    // 2nd vehicle speed (ESP_B)
    if (addr == 0x155) {
      // Disable controls if speeds from DI (Drive Inverter) and ESP ECUs are too far apart.
      float esp_speed = (((GET_BYTE(to_push, 6) & 0x0FU) << 6) | (GET_BYTE(to_push, 5) >> 2)) * 0.5 / 3.6;
      speed_mismatch_check(esp_speed);
    }

    // Gas pressed
    if (addr == 0x118) {
      gas_pressed = (GET_BYTE(to_push, 4) != 0U);
    }

    // Brake pressed
    if (addr == 0x145) {
      brake_pressed = ((GET_BYTE(to_push, 3) >> 5) & 0x03U) == 2U;
    }

    // Cruise and Autopark/Summon state
    if (addr == 0x286) {
      // Autopark state
      int autopark_state = (GET_BYTE(to_push, 3) >> 1) & 0x0FU;  // DI_autoparkState
      bool tesla_autopark_now = (autopark_state == 3) ||  // ACTIVE
                                (autopark_state == 4) ||  // COMPLETE
                                (autopark_state == 9);    // SELFPARK_STARTED

      tesla_latch_rising_edge(tesla_autopark_now, &tesla_autopark_prev, &tesla_autopark, cruise_engaged_prev);

      // Cruise state
      int cruise_state = (GET_BYTE(to_push, 1) >> 4) & 0x07U;
      bool cruise_engaged = (cruise_state == 2) ||  // ENABLED
                            (cruise_state == 3) ||  // STANDSTILL
                            (cruise_state == 4) ||  // OVERRIDE
                            (cruise_state == 6) ||  // PRE_FAULT
                            (cruise_state == 7);    // PRE_CANCEL
      cruise_engaged = cruise_engaged && !tesla_autopark;

      pcm_cruise_check(cruise_engaged);
    }

    if (addr == 0x155) {
      vehicle_moving = !GET_BIT(to_push, 41U);  // ESP_vehicleStandstillSts
    }
  }

  if (bus == 2) {
    // DAS_control
    if (addr == 0x2b9) {
      // "AEB_ACTIVE"
      tesla_stock_aeb = (GET_BYTE(to_push, 2) & 0x03U) == 1U;
    }

    // DAS_steeringControl
    if (addr == 0x488) {
      int steering_control_type = GET_BYTE(to_push, 2) >> 5;  // DAS_steeringControlType
      if (tesla_hw1) {
        steering_control_type = GET_BYTE(to_push, 2) >> 6;  // 2 bits
      }
      bool tesla_stock_lkas_now = steering_control_type == 2;  // "LANE_KEEP_ASSIST"

      tesla_latch_rising_edge(tesla_stock_lkas_now, &tesla_stock_lkas_prev, &tesla_stock_lkas, controls_allowed);
    }
  }

  generic_rx_checks((addr == 0x488) && (bus == 0));  // DAS_steeringControl
  generic_rx_checks((addr == 0x27d) && (bus == 0) && !tesla_hw1);  // APS_eacMonitor, not on HW1

  if (tesla_longitudinal) {
    generic_rx_checks((addr == 0x2b9) && (bus == 0));
  }
}


static bool tesla_tx_hook(const CANPacket_t *to_send) {
  const SteeringLimits TESLA_STEERING_LIMITS = {
    .max_angle = 3600,  // 360 deg, EPAS faults above this
    .angle_deg_to_can = 10,
    .frequency = 50U,
  };

  // NOTE: based off TESLA_MODEL_Y to match openpilot
  const AngleSteeringParams TESLA_STEERING_PARAMS = {
    .slip_factor = -0.000580374383851451,  // calc_slip_factor(VM)
    .steer_ratio = 12.,
    .wheelbase = 2.89,
  };

  // NOTE: based off TESLA_MODEL_S_HW1, with the ratio of the quicker steering later ones may have, to match openpilot
  const AngleSteeringParams TESLA_HW1_STEERING_PARAMS = {
    .slip_factor = -0.0005666493972504899,  // calc_slip_factor(VM)
    .steer_ratio = 11.7,
    .wheelbase = 2.96,
  };

  const LongitudinalLimits TESLA_LONG_LIMITS = {
    .max_accel = 425,       // 2 m/s^2
    .min_accel = 288,       // -3.48 m/s^2
    .inactive_accel = 375,  // 0. m/s^2
  };

  bool tx = true;
  int addr = GET_ADDR(to_send);
  bool violation = false;

  // Don't send any messages when Autopark is active
  if (tesla_autopark) {
    violation = true;
  }

  // Steering control: (0.1 * val) - 1638.35 in deg.
  if (addr == 0x488) {
    // We use 1/10 deg as a unit here
    int raw_angle_can = ((GET_BYTE(to_send, 0) & 0x7FU) << 8) | GET_BYTE(to_send, 1);
    int desired_angle = raw_angle_can - 16384;
    int steer_control_type = GET_BYTE(to_send, 2) >> 5;  // DAS_steeringControlType
    // HW1 only has the top 2 of the 3 bits, so neither car takes the other's ANGLE_CONTROL
    const int angle_control = tesla_hw1 ? 2 : 1;
    bool steer_control_enabled = steer_control_type == angle_control;

    const AngleSteeringParams steering_params = tesla_hw1 ? TESLA_HW1_STEERING_PARAMS : TESLA_STEERING_PARAMS;
    if (steer_angle_cmd_checks_vm(desired_angle, steer_control_enabled, TESLA_STEERING_LIMITS, steering_params)) {
      violation = true;
    }

    bool valid_steer_control_type = (steer_control_type == 0) ||  // NONE
                                    steer_control_enabled;        // ANGLE_CONTROL
    if (!valid_steer_control_type) {
      violation = true;
    }

    if (tesla_stock_lkas) {
      // Don't allow any steering commands when stock LKAS is active
      violation = true;
    }
  }

  // DAS_control: longitudinal control message
  if (addr == 0x2b9) {
    // No AEB events may be sent by openpilot
    int aeb_event = GET_BYTE(to_send, 2) & 0x03U;
    if (aeb_event != 0) {
      violation = true;
    }

    // Don't send long/cancel messages when the stock AEB system is active
    if (tesla_stock_aeb) {
      violation = true;
    }

    int raw_accel_max = ((GET_BYTE(to_send, 6) & 0x1FU) << 4) | (GET_BYTE(to_send, 5) >> 4);
    int raw_accel_min = ((GET_BYTE(to_send, 5) & 0x0FU) << 5) | (GET_BYTE(to_send, 4) >> 3);
    int acc_state = GET_BYTE(to_send, 1) >> 4;

    if (tesla_longitudinal) {
      // Prevent both acceleration from being negative, as this could cause the car to reverse after coming to standstill
      if ((raw_accel_max < TESLA_LONG_LIMITS.inactive_accel) && (raw_accel_min < TESLA_LONG_LIMITS.inactive_accel)) {
        violation = true;
      }

      // Don't allow any acceleration limits above the safety limits
      violation |= longitudinal_accel_checks(raw_accel_max, TESLA_LONG_LIMITS);
      violation |= longitudinal_accel_checks(raw_accel_min, TESLA_LONG_LIMITS);
    } else {
      // Can only send cancel longitudinal messages when not controlling longitudinal
      if (acc_state != 13) {  // ACC_CANCEL_GENERIC_SILENT
        violation = true;
      }

      // No actuation is allowed when not controlling longitudinal
      if ((raw_accel_max != TESLA_LONG_LIMITS.inactive_accel) || (raw_accel_min != TESLA_LONG_LIMITS.inactive_accel)) {
        violation = true;
      }
    }
  }

  if (violation) {
    tx = false;
  }

  return tx;
}

static int tesla_fwd_hook(int bus_num, int addr) {
  int bus_fwd = -1;

  if (bus_num == 0) {
    // Party to autopilot
    bus_fwd = 2;
  }

  if (bus_num == 2) {
    bool block_msg = false;
    if (!tesla_autopark) {
      // APS_eacMonitor, not on HW1
      if (!tesla_hw1 && (addr == 0x27d)) {
        block_msg = true;
      }

      // DAS_steeringControl
      if ((addr == 0x488) && !tesla_stock_lkas) {
        block_msg = true;
      }

      // DAS_control
      if (tesla_longitudinal && (addr == 0x2b9) && !tesla_stock_aeb) {
        block_msg = true;
      }
    }

    if (!block_msg) {
      bus_fwd = 0;
    }
  }

  return bus_fwd;
}

static safety_config tesla_init(uint16_t param) {

  static const CanMsg TESLA_M3_Y_TX_MSGS[] = {
    {0x488, 0, 4},  // DAS_steeringControl
    {0x2b9, 0, 8},  // DAS_control
    {0x27D, 0, 3},  // APS_eacMonitor
  };

  static const CanMsg TESLA_HW1_TX_MSGS[] = {
    {0x488, 0, 4},  // DAS_steeringControl
    {0x2b9, 0, 8},  // DAS_control
  };

  const int TESLA_FLAG_HW1 = 4;
  tesla_hw1 = GET_FLAG(param, TESLA_FLAG_HW1);

#ifdef ALLOW_DEBUG
  const int TESLA_FLAG_LONGITUDINAL_CONTROL = 1;
  tesla_longitudinal = GET_FLAG(param, TESLA_FLAG_LONGITUDINAL_CONTROL);
#endif

  tesla_stock_aeb = false;
  tesla_stock_lkas = false;
  tesla_stock_lkas_prev = false;
  // we need to assume Autopark/Summon on startup since DI_state is a low freq msg.
  // this is so that we don't fault if starting while these systems are active
  tesla_autopark = true;
  tesla_autopark_prev = false;

  static RxCheck tesla_model3_y_rx_checks[] = {
    {.msg = {{0x2b9, 2, 8, .check_checksum = true, .max_counter = 7U, .frequency = 25U}, { 0 }, { 0 }}},    // DAS_control
    {.msg = {{0x488, 2, 4, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},   // DAS_steeringControl
    {.msg = {{0x257, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},   // DI_speed (speed in kph)
    {.msg = {{0x155, 0, 8, .check_checksum = true, .max_counter = 15U, .quality_flag = true, .frequency = 50U}, { 0 }, { 0 }}},   // ESP_B (2nd speed in kph)
    {.msg = {{0x370, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 100U}, { 0 }, { 0 }}},  // EPAS3S_sysStatus (steering angle)
    {.msg = {{0x118, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 100U}, { 0 }, { 0 }}},  // DI_systemStatus (gas pedal)
    {.msg = {{0x145, 0, 8, .check_checksum = true, .max_counter = 15U, .quality_flag = true, .frequency = 50U}, { 0 }, { 0 }}},   // ESP_status (brakes)
    {.msg = {{0x286, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 10U}, { 0 }, { 0 }}},   // DI_state (acc state)
    {.msg = {{0x311, 0, 7, .check_checksum = true, .max_counter = 15U, .frequency = 10U}, { 0 }, { 0 }}},   // UI_warning (blinkers, buckle switch & doors)
  };

  safety_config ret = BUILD_SAFETY_CFG(tesla_model3_y_rx_checks, TESLA_M3_Y_TX_MSGS);
  if (tesla_hw1) {
    static RxCheck tesla_hw1_rx_checks[] = {
      {.msg = {{0x2b9, 2, 8, .check_checksum = true, .max_counter = 7U, .frequency = 25U}, { 0 }, { 0 }}},    // DAS_control
      {.msg = {{0x488, 2, 4, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},   // DAS_steeringControl
      {.msg = {{0x118, 0, 6, .check_checksum = true, .max_counter = 15U, .frequency = 100U}, { 0 }, { 0 }}},  // DI_torque2 (speed in mph)
      {.msg = {{0x155, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},   // ESP_B (2nd speed in kph), quality flag unknown
      {.msg = {{0x370, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 25U}, { 0 }, { 0 }}},   // EPAS_sysStatus (steering angle)
      {.msg = {{0x108, 0, 8, .check_checksum = true, .max_counter = 7U, .frequency = 100U}, { 0 }, { 0 }}},   // DI_torque1 (gas pedal)
      {.msg = {{0x20a, 0, 8, .quality_flag = true, .frequency = 50U}, { 0 }, { 0 }}},                         // BrakeMessage (brakes), has no checksum or counter
      {.msg = {{0x368, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 10U}, { 0 }, { 0 }}},   // DI_state (acc state)
    };

    ret = BUILD_SAFETY_CFG(tesla_hw1_rx_checks, TESLA_HW1_TX_MSGS);
  }
  return ret;
}

const safety_hooks tesla_hooks = {
  .init = tesla_init,
  .rx = tesla_rx_hook,
  .tx = tesla_tx_hook,
  .fwd = tesla_fwd_hook,
  .get_counter = tesla_get_counter,
  .get_checksum = tesla_get_checksum,
  .compute_checksum = tesla_compute_checksum,
  .get_quality_flag_valid = tesla_get_quality_flag_valid,
};
