#include "safety_volkswagen_common.h"

// lateral limits
const CurvatureSteeringLimits VOLKSWAGEN_MEB_STEERING_LIMITS = {
  .max_curvature = 29105,
  .curvature_to_can = 149253.7313,
  .frequency = 50U,                  // Hz
  .max_steer_power = 125,
};

// longitudinal limits
// acceleration in m/s2 * 1000 to avoid floating point math
const LongitudinalLimits VOLKSWAGEN_MEB_LONG_LIMITS = {
  .max_accel = 2000,
  .min_accel = -3500,
  .inactive_accel = 3010,  // VW sends one increment above the max range when inactive
};

#define MSG_ESC_51      0x0FC   // RX, for wheel speeds
#define MSG_ESP_21      0x0FD   // RX, redundant vehicle speed source
#define MSG_Motor_51    0x10B   // RX for TSK state and accel pedal
#define MSG_QFK_01      0x13D   // RX, for measured curvature
#define MSG_ACC_18      0x14D   // TX by OP, ACC control instructions to the drivetrain coordinator
#define MSG_KLR_01      0x25D   // TX by OP, for capacitive steering wheel
#define MSG_TA_01       0x26B   // TX by OP, Travel Assist status
#define MSG_ACC_19      0x300   // TX by OP, ACC HUD data to the instrument cluster
#define MSG_HCA_03      0x303   // TX by OP, curvature steering

// ACC_18.ACC_Anforderung_HMS, the states openpilot is allowed to request
#define VOLKSWAGEN_MEB_HMS_KEINE_ANFORDERUNG   0U
#define VOLKSWAGEN_MEB_HMS_HALTEN              1U
#define VOLKSWAGEN_MEB_HMS_ANFAHREN            4U
#define VOLKSWAGEN_MEB_HMS_LOESEN_UEBER_RAMPE  5U

// ACC_18.ACC_Status_ACC, the states that tell the drivetrain ACC is regulating
#define VOLKSWAGEN_MEB_ACC_AKTIV_REGELT        3U
#define VOLKSWAGEN_MEB_ACC_OVERRIDE            4U

// Transmit of GRA_ACC_01 is allowed on bus 0 and 2 to keep compatibility with gateway and camera integration
const CanMsg VOLKSWAGEN_MEB_STOCK_TX_MSGS[] = {{MSG_HCA_03, 0, 24}, {MSG_GRA_ACC_01, 0, 8}, {MSG_GRA_ACC_01, 2, 8}, {MSG_LDW_02, 0, 8},
                                               {MSG_KLR_01, 0, 8}, {MSG_KLR_01, 2, 8}};
const CanMsg VOLKSWAGEN_MEB_LONG_TX_MSGS[] = {{MSG_HCA_03, 0, 24}, {MSG_LDW_02, 0, 8}, {MSG_KLR_01, 0, 8}, {MSG_KLR_01, 2, 8},
                                              {MSG_ACC_19, 0, 48}, {MSG_ACC_18, 0, 32}, {MSG_TA_01, 0, 8}};

#define VOLKSWAGEN_MEB_COMMON_RX_CHECKS                                                                                \
  {.msg = {{MSG_LH_EPS_03, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 100U}, { 0 }, { 0 }}},       \
  {.msg = {{MSG_MOTOR_14, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 10U}, { 0 }, { 0 }}},         \
  {.msg = {{MSG_GRA_ACC_01, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 33U}, { 0 }, { 0 }}},       \
  {.msg = {{MSG_QFK_01, 0, 32, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},          \
  {.msg = {{MSG_ESP_21, 0, 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},

RxCheck volkswagen_meb_rx_checks[] = {
  VOLKSWAGEN_MEB_COMMON_RX_CHECKS
  {.msg = {{MSG_Motor_51, 0, 32, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},
  {.msg = {{MSG_ESC_51, 0, 48, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},
};

RxCheck volkswagen_meb_gen2_rx_checks[] = {
  VOLKSWAGEN_MEB_COMMON_RX_CHECKS
  {.msg = {{MSG_Motor_51, 0, 48, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},
  {.msg = {{MSG_ESC_51, 0, 64, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},
};

const uint16_t FLAG_VOLKSWAGEN_MEB_ALT_CRC = 2;

bool volkswagen_meb_alt_crc = false;

static uint32_t volkswagen_meb_compute_crc(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);
  int len = GET_LEN(to_push);

  // This is CRC-8H2F/AUTOSAR with a twist. See the OpenDBC implementation
  // of this algorithm for a version with explanatory comments.

  uint8_t crc = 0xFFU;
  for (int i = 1; i < len; i++) {
    crc ^= (uint8_t)GET_BYTE(to_push, i);
    crc = volkswagen_crc8_lut_8h2f[crc];
  }

  uint8_t counter = volkswagen_mqb_get_counter(to_push);
  if (addr == MSG_LH_EPS_03) {
    crc ^= (uint8_t[]){0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5,0xF5}[counter];
  } else if (addr == MSG_MOTOR_14) {
    crc ^= (uint8_t[]){0x1F,0x28,0xC6,0x85,0xE6,0xF8,0xB0,0x19,0x5B,0x64,0x35,0x21,0xE4,0xF7,0x9C,0x24}[counter];
  } else if (addr == MSG_GRA_ACC_01) {
    crc ^= (uint8_t[]){0x6A,0x38,0xB4,0x27,0x22,0xEF,0xE1,0xBB,0xF8,0x80,0x84,0x49,0xC7,0x9E,0x1E,0x2B}[counter];
  } else if (addr == MSG_QFK_01) {
    crc ^= (uint8_t[]){0x20,0xCA,0x68,0xD5,0x1B,0x31,0xE2,0xDA,0x08,0x0A,0xD4,0xDE,0x9C,0xE4,0x35,0x5B}[counter];
  } else if (addr == MSG_ESP_21) {
    crc ^= (uint8_t[]){0xB4,0xEF,0xF8,0x49,0x1E,0xE5,0xC2,0xC0,0x97,0x19,0x3C,0xC9,0xF1,0x98,0xD6,0x61}[counter];
  } else if ((addr == MSG_ESC_51) || (addr == MSG_Motor_51)) {
    crc ^= (uint8_t[]){0x77,0x5C,0xA0,0x89,0x4B,0x7C,0xBB,0xD6,0x1F,0x6C,0x4F,0xF6,0x20,0x2B,0x43,0xDD}[counter];
  } else {
    // Undefined CAN message, CRC check expected to fail
  }
  crc = volkswagen_crc8_lut_8h2f[crc];

  return (uint8_t)(crc ^ 0xFFU);
}

static uint32_t volkswagen_meb_alt_crc_compute(const CANPacket_t *to_push) {
  uint32_t ret = volkswagen_meb_compute_crc(to_push);
  int addr = GET_ADDR(to_push);
  int len = 0;
  if (volkswagen_meb_alt_crc) {
    if (addr == MSG_QFK_01) {
      len = 28;
    } else if (addr == MSG_ESC_51) {
      len = 60;
    } else if (addr == MSG_Motor_51) {
      len = 44;
    } else {
      len = 0;
    }
  }

  if (len > 0) {
    uint8_t crc = 0xFFU;
    for (int i = 1; i < len; i++) {
      crc ^= (uint8_t)GET_BYTE(to_push, i);
      crc = volkswagen_crc8_lut_8h2f[crc];
    }

    uint8_t counter = volkswagen_mqb_get_counter(to_push);
    if (addr == MSG_QFK_01) {
      crc ^= (uint8_t[]){0x18,0x71,0x10,0x8D,0xD7,0xAA,0xB0,0x78,0xAC,0x12,0xAE,0x0C,0xDD,0xF1,0x85,0x68}[counter];
    } else if (addr == MSG_ESC_51) {
      crc ^= (uint8_t[]){0x69,0xDC,0xF9,0x64,0x6A,0xCE,0x55,0x2C,0xC4,0x38,0x8F,0xD1,0xC6,0x43,0xB4,0xB1}[counter];
    } else if (addr == MSG_Motor_51) {
      crc ^= (uint8_t[]){0x2C,0xB1,0x1A,0x75,0xBB,0x65,0x79,0x47,0x81,0x2B,0xCC,0x96,0x17,0xDB,0xC0,0x94}[counter];
    } else {
      // Undefined CAN message, CRC check expected to fail
    }

    crc = (uint8_t)(volkswagen_crc8_lut_8h2f[crc] ^ 0xFFU);
    if (crc == GET_BYTE(to_push, 0)) {
      ret = crc;
    }
  }
  return ret;
}

static safety_config volkswagen_meb_init(uint16_t param) {
  volkswagen_set_button_prev = false;
  volkswagen_resume_button_prev = false;
  volkswagen_meb_alt_crc = GET_FLAG(param, FLAG_VOLKSWAGEN_MEB_ALT_CRC);

#ifdef ALLOW_DEBUG
  volkswagen_longitudinal = GET_FLAG(param, FLAG_VOLKSWAGEN_LONG_CONTROL);
#endif

  gen_crc_lookup_table_8(0x2F, volkswagen_crc8_lut_8h2f);
  safety_config ret;
  if (volkswagen_longitudinal && volkswagen_meb_alt_crc) {
    ret = BUILD_SAFETY_CFG(volkswagen_meb_gen2_rx_checks, VOLKSWAGEN_MEB_LONG_TX_MSGS);
  } else if (volkswagen_longitudinal) {
    ret = BUILD_SAFETY_CFG(volkswagen_meb_rx_checks, VOLKSWAGEN_MEB_LONG_TX_MSGS);
  } else if (volkswagen_meb_alt_crc) {
    ret = BUILD_SAFETY_CFG(volkswagen_meb_gen2_rx_checks, VOLKSWAGEN_MEB_STOCK_TX_MSGS);
  } else {
    ret = BUILD_SAFETY_CFG(volkswagen_meb_rx_checks, VOLKSWAGEN_MEB_STOCK_TX_MSGS);
  }
  return ret;
}

static void volkswagen_meb_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  if (bus == 0) {
    // Update in-motion state by sampling wheel speeds
    if (addr == MSG_ESC_51) {
      // sum 4 wheel speeds
      uint32_t speed = 0U;
      for (int i = 8; i < 16; i += 2) {
        speed += GET_BYTES(to_push, i, 2);
      }
      vehicle_moving = speed != 0U;
      UPDATE_VEHICLE_SPEED((float)speed / 4.0 * 0.0075 / 3.6);
    }

    // Check vehicle speed with redundant source
    // Signal: ESP_21.ESP_v_Signal
    if (addr == MSG_ESP_21) {
      UPDATE_VEHICLE_SPEED_2((float)GET_BYTES(to_push, 4, 2) * 0.01 / 3.6);
    }

    // Signal: QFK_01.Curvature (absolute curvature)
    // Signal: QFK_01.Curvature_VZ (direction)
    if (addr == MSG_QFK_01) {
      int current_curvature = GET_BYTES(to_push, 5, 2) & 0x7FFFU;
      if (!GET_BIT(to_push, 55U)) {
        current_curvature *= -1;
      }
      update_sample(&curvature_state.meas, current_curvature);
    }

    // Update driver input torque samples
    // Signal: LH_EPS_03.EPS_Lenkmoment (absolute torque)
    // Signal: LH_EPS_03.EPS_VZ_Lenkmoment (direction)
    if (addr == MSG_LH_EPS_03) {
      int torque_driver_new = GET_BYTES(to_push, 5, 2) & 0x3FFU;
      if (GET_BIT(to_push, 55U)) {
        torque_driver_new *= -1;
      }
      update_sample(&torque_driver, torque_driver_new);
    }

    if (addr == MSG_Motor_51) {
      // Always exit controls on main switch off
      // Signal: Motor_51.TSK_Status
      int acc_status = GET_BYTE(to_push, 11) & 0x7U;
      bool cruise_engaged = (acc_status == 3) || (acc_status == 4) || (acc_status == 5);
      acc_main_on = cruise_engaged || (acc_status == 2);

      if (!volkswagen_longitudinal) {
        pcm_cruise_check(cruise_engaged);
      }

      if (!acc_main_on) {
        controls_allowed = false;
      }

      // Signal: Motor_51.Accel_Pedal_Pressure
      gas_pressed = ((GET_BYTES(to_push, 1, 2) >> 4) & 0x1FFU) != 0U;
    }

    if (addr == MSG_GRA_ACC_01) {
      // If using openpilot longitudinal, enter controls on falling edge of Set or Resume with main switch on
      // Signal: GRA_ACC_01.GRA_Tip_Setzen
      // Signal: GRA_ACC_01.GRA_Tip_Wiederaufnahme
      if (volkswagen_longitudinal) {
        bool set_button = GET_BIT(to_push, 16U);
        bool resume_button = GET_BIT(to_push, 19U);
        if ((volkswagen_set_button_prev && !set_button) || (volkswagen_resume_button_prev && !resume_button)) {
          controls_allowed = acc_main_on;
        }
        volkswagen_set_button_prev = set_button;
        volkswagen_resume_button_prev = resume_button;
      }

      // Always exit controls on rising edge of Cancel
      // Signal: GRA_ACC_01.GRA_Abbrechen
      if (GET_BIT(to_push, 13U)) {
        controls_allowed = false;
      }
    }

    // Signal: Motor_14.MO_Fahrer_bremst (ECU detected brake pedal switch F63)
    if (addr == MSG_MOTOR_14) {
      brake_pressed = GET_BIT(to_push, 28U);
    }
  }

  bool stock_ecu_detected = (bus == 0) && ((addr == MSG_HCA_03) || (addr == MSG_LDW_02));
  stock_ecu_detected |= volkswagen_longitudinal && (bus == 0) && ((addr == MSG_ACC_19) || (addr == MSG_ACC_18) || (addr == MSG_TA_01));
  stock_ecu_detected |= (bus == 2) && (addr == MSG_KLR_01);
  generic_rx_checks(stock_ecu_detected);
}

static bool volkswagen_meb_tx_hook(const CANPacket_t *to_send) {
  int addr = GET_ADDR(to_send);
  bool tx = true;

  // Safety check for ACC_18 acceleration requests
  // To avoid floating point math, scale upward and compare to pre-scaled safety m/s2 boundaries
  if (addr == MSG_ACC_18) {
    // Signal: ACC_18.ACC_Sollbeschleunigung_02 (acceleration in m/s2, scale 0.005, offset -7.22)
    int desired_accel = ((GET_BYTES(to_send, 3, 2) & 0x7FFU) * 5U) - 7220U;
    // MEB inactive accel is 3.01, but we also need to send 0.0 for gas override
    bool accel_override = controls_allowed && (desired_accel == 0);
    if (!accel_override && longitudinal_accel_checks(desired_accel, VOLKSWAGEN_MEB_LONG_LIMITS)) {
      tx = false;
    }

    // Signal: ACC_18.ACC_Anforderung_HMS
    // The drivetrain acts on these with ACC disengaged: PARKEN engages the EPB, from rolling as well as
    // at a stop, and HALTEN holds the car at a standstill. Only the release states are unconditional,
    // as the disengage ramp sends LOESEN_UEBER_RAMPE after controls are no longer allowed.
    uint8_t hold_type = (GET_BYTE(to_send, 9) >> 5) & 0x7U;
    bool hold_type_allowed = (hold_type == VOLKSWAGEN_MEB_HMS_KEINE_ANFORDERUNG) ||
                             (hold_type == VOLKSWAGEN_MEB_HMS_LOESEN_UEBER_RAMPE) ||
                             (controls_allowed && ((hold_type == VOLKSWAGEN_MEB_HMS_HALTEN) ||
                                                   (hold_type == VOLKSWAGEN_MEB_HMS_ANFAHREN)));
    if (!hold_type_allowed) {
      tx = false;
    }

    // Signal: ACC_18.ACC_Status_ACC
    // Claiming ACC is regulating is what makes the drivetrain act on our requests, so it may only be
    // sent while controls are allowed. Standby, off and the fault state stay available for the HUD.
    uint8_t acc_status = (GET_BYTE(to_send, 7) >> 4) & 0x7U;
    bool acc_status_active = (acc_status == VOLKSWAGEN_MEB_ACC_AKTIV_REGELT) ||
                             (acc_status == VOLKSWAGEN_MEB_ACC_OVERRIDE);
    if (acc_status_active && !controls_allowed) {
      tx = false;
    }
  }

  // Safety check for HCA_03 curvature and steering power
  if (addr == MSG_HCA_03) {
    // Signal: HCA_03.Curvature (absolute curvature)
    // Signal: HCA_03.Curvature_VZ (direction, set for positive curvature)
    int desired_curvature_raw = GET_BYTES(to_send, 3, 2) & 0x7FFFU;
    if (!GET_BIT(to_send, 39U)) {
      desired_curvature_raw *= -1;
    }

    bool steer_req = ((GET_BYTE(to_send, 1) >> 4) & 0xFU) == 4U;
    int steer_power = GET_BYTE(to_send, 2);

    if (steer_curvature_cmd_checks(desired_curvature_raw, steer_power, steer_req, VOLKSWAGEN_MEB_STEERING_LIMITS)) {
      tx = false;
    }
  }

  if ((addr == MSG_GRA_ACC_01) && !controls_allowed) {
    // only allow cancel button: bit 13
    if (!GET_BIT(to_send, 13U)) {
      tx = false;
    }
  }

  return tx;
}

static int volkswagen_meb_fwd_hook(int bus_num, int addr) {
  int bus_fwd = -1;

  switch (bus_num) {
    case 0:
      if (addr == MSG_KLR_01) {
        // openpilot needs to replace the capacitive steering wheel's message to control VW Emergency Assist
        bus_fwd = -1;
      } else {
        // Forward all remaining traffic from Extended CAN onward
        bus_fwd = 2;
      }
      break;
    case 2:
      if ((addr == MSG_HCA_03) || (addr == MSG_LDW_02)) {
        // openpilot takes over LKAS steering control and related HUD messages from the camera
        bus_fwd = -1;
      } else if (volkswagen_longitudinal && ((addr == MSG_ACC_19) || (addr == MSG_ACC_18) || (addr == MSG_TA_01))) {
        // openpilot takes over acceleration/braking control and related HUD messages from the camera and radar
        bus_fwd = -1;
      } else {
        // Forward all remaining traffic from Extended CAN devices to J533 gateway
        bus_fwd = 0;
      }
      break;
    default:
      // No other buses should be in use; fallback to do-not-forward
      bus_fwd = -1;
      break;
  }

  return bus_fwd;
}

const safety_hooks volkswagen_meb_hooks = {
  .init = volkswagen_meb_init,
  .rx = volkswagen_meb_rx_hook,
  .tx = volkswagen_meb_tx_hook,
  .fwd = volkswagen_meb_fwd_hook,
  .get_counter = volkswagen_mqb_get_counter,
  .get_checksum = volkswagen_mqb_get_checksum,
  .compute_checksum = volkswagen_meb_alt_crc_compute,
};
