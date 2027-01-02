#include "safety_hyundai_common.h"

#define HYUNDAI_LIMITS(steer, rate_up, rate_down) { \
  .max_steer = (steer), \
  .max_rate_up = (rate_up), \
  .max_rate_down = (rate_down), \
  .max_rt_delta = 112, \
  .max_rt_interval = 250000, \
  .driver_torque_allowance = 50, \
  .driver_torque_factor = 2, \
  .type = TorqueDriverLimited, \
   /* the EPS faults when the steering angle is above a certain threshold for too long. to prevent this, */ \
   /* we allow setting CF_Lkas_ActToi bit to 0 while maintaining the requested torque value for two consecutive frames */ \
  .min_valid_request_frames = 89, \
  .max_invalid_request_frames = 2, \
  .min_valid_request_rt_interval = 810000,  /* 810ms; a ~10% buffer on cutting every 90 frames */ \
  .has_steer_req_tolerance = true, \
}

const SteeringLimits HYUNDAI_STEERING_LIMITS = HYUNDAI_LIMITS(384, 3, 7);
const SteeringLimits HYUNDAI_STEERING_LIMITS_ALT = HYUNDAI_LIMITS(270, 2, 3);

const LongitudinalLimits HYUNDAI_LONG_LIMITS = {
  .max_accel = 200,   // 1/100 m/s2
  .min_accel = -350,  // 1/100 m/s2
};

#define HYUNDAI_COMMON_TX_MSGS(scc_bus) \
  {0x340, 0,       8},  /* LKAS11 Bus 0                              */ \
  {0x4F1, scc_bus, 4},  /* CLU11 Bus 0 (radar-SCC) or 2 (camera-SCC) */ \
  {0x485, 0,       4},  /* LFAHDA_MFC Bus 0                          */ \

#define HYUNDAI_LONG_COMMON_TX_MSGS(scc_bus) \
  HYUNDAI_COMMON_TX_MSGS(scc_bus)                                       \
  {0x420, 0,       8},  /* SCC11 Bus 0                               */ \
  {0x421, 0,       8},  /* SCC12 Bus 0                               */ \
  {0x50A, 0,       8},  /* SCC13 Bus 0                               */ \
  {0x389, 0,       8},  /* SCC14 Bus 0                               */ \
  {0x4A2, 0,       2},  /* FRT_RADAR11 Bus 0                         */ \

const CanMsg HYUNDAI_TX_MSGS[] = {
  HYUNDAI_COMMON_TX_MSGS(0)
};

const CanMsg HYUNDAI_LONG_TX_MSGS[] = {
  HYUNDAI_LONG_COMMON_TX_MSGS(0)
  {0x38D, 0, 8}, // FCA11 Bus 0
  {0x483, 0, 8}, // FCA12 Bus 0
  {0x7D0, 0, 8}, // radar UDS TX addr Bus 0 (for radar disable)
};

const CanMsg HYUNDAI_CAMERA_SCC_TX_MSGS[] = {
  HYUNDAI_COMMON_TX_MSGS(2)
};

// LFAHDA_MFC is 8 bytes on these
const CanMsg HYUNDAI_CAMERA_SCC_REFRESH_TX_MSGS[] = {
  {0x340, 0, 8},  // LKAS11 Bus 0
  {0x4F1, 2, 4},  // CLU11 Bus 2
  {0x485, 0, 8},  // LFAHDA_MFC Bus 0
};

const CanMsg HYUNDAI_CAMERA_SCC_LONG_TX_MSGS[] = {
  HYUNDAI_LONG_COMMON_TX_MSGS(2)
};

// LFAHDA_MFC is 8 bytes on these too
const CanMsg HYUNDAI_CAN_CANFD_BLENDED_TX_MSGS[] = {
  {0x340, 0, 8},  // LKAS11 Bus 0
  {0x4F1, 0, 4},  // CLU11 Bus 0
  {0x485, 0, 8},  // LFAHDA_MFC Bus 0
};

// HDA2 cars steer over CAN FD, and have the car's messages on bus 1
const CanMsg HYUNDAI_CAN_CANFD_BLENDED_HDA2_TX_MSGS[] = {
  {0x50, 0, 16},   // LKAS Bus 0
  {0x2A4, 0, 24},  // CAM_0x2A4 Bus 0
  {0x4F1, 1, 4},   // CLU11 Bus 1
};

// the camera gets the MDPS status with the torque interface idle
const CanMsg HYUNDAI_SEND_MDPS12_TX_MSGS[] = {
  HYUNDAI_COMMON_TX_MSGS(0)
  {0x251, 2, 8},  // MDPS12 Bus 2
};

#define HYUNDAI_COMMON_RX_CHECKS(legacy, pt_bus)                                                                                              \
  {.msg = {{0x260, (pt_bus), 8, .check_checksum = true, .max_counter = 3U, .frequency = 100U},                                       \
           {0x371, (pt_bus), 8, .frequency = 100U}, { 0 }}},                                                                         \
  {.msg = {{0x386, (pt_bus), 8, .check_checksum = !(legacy), .max_counter = (legacy) ? 0U : 15U, .frequency = 100U}, { 0 }, { 0 }}}, \
  {.msg = {{0x394, (pt_bus), 8, .check_checksum = !(legacy), .max_counter = (legacy) ? 0U : 7U, .frequency = 100U}, { 0 }, { 0 }}},  \
  {.msg = {{0x251, (pt_bus), 8, .check_checksum = false, .frequency = 50U}, { 0 }, { 0 }}},                                          \

#define HYUNDAI_SCC12_ADDR_CHECK(scc_bus)                                                                                  \
  {.msg = {{0x421, (scc_bus), 8, .check_checksum = true, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}}, \

// the counter isn't checked here, since it isn't proven on every car with stock longitudinal
#define HYUNDAI_CLU11_ADDR_CHECK \
  {.msg = {{0x4F1, 0, 4, .check_checksum = false, .frequency = 50U}, { 0 }, { 0 }}}, \

// SCC12 has its own layout, checksum, and counter on the cars with both CAN and CAN FD messages
#define HYUNDAI_CAN_CANFD_BLENDED_RX_CHECKS(pt_bus)                                                             \
  HYUNDAI_COMMON_RX_CHECKS(false, (pt_bus))                                                                     \
  {.msg = {{0x421, (pt_bus), 8, .check_checksum = true, .max_counter = 14U, .frequency = 50U}, { 0 }, { 0 }}},  \
  {.msg = {{0x4F1, (pt_bus), 4, .check_checksum = false, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}}, \

#define HYUNDAI_FCEV_GAS_ADDR_CHECK \
  {.msg = {{0x91, 0, 8, .check_checksum = false, .frequency = 100U}, { 0 }, { 0 }}}, \

RxCheck hyundai_rx_checks[] = {
   HYUNDAI_COMMON_RX_CHECKS(false, 0)
   HYUNDAI_CLU11_ADDR_CHECK
   HYUNDAI_SCC12_ADDR_CHECK(0)
};

RxCheck hyundai_fcev_rx_checks[] = {
  HYUNDAI_COMMON_RX_CHECKS(false, 0)
  HYUNDAI_CLU11_ADDR_CHECK
  HYUNDAI_SCC12_ADDR_CHECK(0)
  HYUNDAI_FCEV_GAS_ADDR_CHECK
};

RxCheck hyundai_cam_scc_rx_checks[] = {
  HYUNDAI_COMMON_RX_CHECKS(false, 0)
  HYUNDAI_CLU11_ADDR_CHECK
  HYUNDAI_SCC12_ADDR_CHECK(2)
};

RxCheck hyundai_long_rx_checks[] = {
  HYUNDAI_COMMON_RX_CHECKS(false, 0)
  // Use CLU11 (buttons) to manage controls allowed instead of SCC cruise state
  {.msg = {{0x4F1, 0, 4, .check_checksum = false, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},
};

RxCheck hyundai_fcev_long_rx_checks[] = {
  HYUNDAI_COMMON_RX_CHECKS(false, 0)
  // Use CLU11 (buttons) to manage controls allowed instead of SCC cruise state
  {.msg = {{0x4F1, 0, 4, .check_checksum = false, .max_counter = 15U, .frequency = 50U}, { 0 }, { 0 }}},
  HYUNDAI_FCEV_GAS_ADDR_CHECK
};

RxCheck hyundai_can_canfd_blended_rx_checks[] = {
  HYUNDAI_CAN_CANFD_BLENDED_RX_CHECKS(0)
};

RxCheck hyundai_can_canfd_blended_hda2_rx_checks[] = {
  HYUNDAI_CAN_CANFD_BLENDED_RX_CHECKS(1)
};

// older hyundai models have less checks due to missing counters and checksums
RxCheck hyundai_legacy_rx_checks[] = {
  HYUNDAI_COMMON_RX_CHECKS(true, 0)
  HYUNDAI_CLU11_ADDR_CHECK
  HYUNDAI_SCC12_ADDR_CHECK(0)
};

const int HYUNDAI_PARAM_SEND_MDPS12 = 32768;

bool hyundai_legacy = false;
bool hyundai_send_mdps12 = false;


static uint8_t hyundai_get_counter(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);

  uint8_t cnt = 0;
  if (addr == 0x260) {
    cnt = (GET_BYTE(to_push, 7) >> 4) & 0x3U;
  } else if (addr == 0x386) {
    cnt = ((GET_BYTE(to_push, 3) >> 6) << 2) | (GET_BYTE(to_push, 1) >> 6);
  } else if (addr == 0x394) {
    cnt = (GET_BYTE(to_push, 1) >> 5) & 0x7U;
  } else if (addr == 0x421) {
    cnt = hyundai_can_canfd_blended ? (GET_BYTE(to_push, 1) >> 4) : (GET_BYTE(to_push, 7) & 0xFU);
  } else if (addr == 0x4F1) {
    cnt = (GET_BYTE(to_push, 3) >> 4) & 0xFU;
  } else {
  }
  return cnt;
}

static uint32_t hyundai_get_checksum(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);

  uint8_t chksum = 0;
  if (addr == 0x260) {
    chksum = GET_BYTE(to_push, 7) & 0xFU;
  } else if (addr == 0x386) {
    chksum = ((GET_BYTE(to_push, 7) >> 6) << 2) | (GET_BYTE(to_push, 5) >> 6);
  } else if (addr == 0x394) {
    chksum = GET_BYTE(to_push, 6) & 0xFU;
  } else if (addr == 0x421) {
    chksum = hyundai_can_canfd_blended ? GET_BYTE(to_push, 0) : (GET_BYTE(to_push, 7) >> 4);
  } else {
  }
  return chksum;
}

static uint32_t hyundai_compute_checksum(const CANPacket_t *to_push) {
  int addr = GET_ADDR(to_push);

  uint8_t chksum = 0;
  if (addr == 0x386) {
    // count the bits
    for (int i = 0; i < 8; i++) {
      uint8_t b = GET_BYTE(to_push, i);
      for (int j = 0; j < 8; j++) {
        uint8_t bit = 0;
        // exclude checksum and counter
        if (((i != 1) || (j < 6)) && ((i != 3) || (j < 6)) && ((i != 5) || (j < 6)) && ((i != 7) || (j < 6))) {
          bit = (b >> (uint8_t)j) & 1U;
        }
        chksum += bit;
      }
    }
    chksum = (chksum ^ 9U) & 15U;
  } else if ((addr == 0x421) && hyundai_can_canfd_blended) {
    // CRC-8 SAE J1850 of all bytes after the checksum
    chksum = 0x22U;
    for (int i = 1; i < 8; i++) {
      chksum ^= GET_BYTE(to_push, i);
      for (int j = 0; j < 8; j++) {
        if ((chksum & 0x80U) != 0U) {
          chksum = (uint8_t)((chksum << 1) ^ 0x1DU);
        } else {
          chksum <<= 1;
        }
      }
    }
    chksum ^= 0xDFU;
  } else {
    // sum of nibbles
    for (int i = 0; i < 8; i++) {
      if ((addr == 0x394) && (i == 7)) {
        continue; // exclude
      }
      uint8_t b = GET_BYTE(to_push, i);
      if (((addr == 0x260) && (i == 7)) || ((addr == 0x394) && (i == 6)) || ((addr == 0x421) && (i == 7))) {
        b &= (addr == 0x421) ? 0x0FU : 0xF0U; // remove checksum
      }
      chksum += (b % 16U) + (b / 16U);
    }
    chksum = (16U - (chksum %  16U)) % 16U;
  }

  return chksum;
}

static void hyundai_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  const int pt_bus = hyundai_canfd_hda2 ? 1 : 0;

  // SCC12 is on bus 2 for camera-based SCC cars, with the car's other messages on all others
  if (addr == 0x421) {
    if (((bus == pt_bus) && !hyundai_camera_scc) || ((bus == 2) && hyundai_camera_scc)) {
      // 2 bits: 28-29 on the cars with both CAN and CAN FD messages, 13-14 on all others
      int cruise_engaged = (GET_BYTES(to_push, 0, 4) >> (hyundai_can_canfd_blended ? 28U : 13U)) & 0x3U;
      hyundai_common_cruise_state_check(cruise_engaged);
    }
  }

  if (bus == pt_bus) {
    if (addr == 0x251) {
      int torque_driver_new = (GET_BYTES(to_push, 0, 2) & 0x7ffU) - 1024U;
      // update array of samples
      update_sample(&torque_driver, torque_driver_new);
    }

    // ACC steering wheel buttons
    if (addr == 0x4F1) {
      int cruise_button = GET_BYTE(to_push, 0) & 0x7U;
      bool main_button = GET_BIT(to_push, 3U);
      hyundai_common_cruise_buttons_check(cruise_button, main_button);
    }

    // gas press, different for EV, hybrid, and ICE models
    if ((addr == 0x371) && hyundai_ev_gas_signal) {
      gas_pressed = (((GET_BYTE(to_push, 4) & 0x7FU) << 1) | GET_BYTE(to_push, 3) >> 7) != 0U;
    } else if ((addr == 0x371) && hyundai_hybrid_gas_signal) {
      gas_pressed = GET_BYTE(to_push, 7) != 0U;
    } else if ((addr == 0x91) && hyundai_fcev_gas_signal) {
      gas_pressed = GET_BYTE(to_push, 6) != 0U;
    } else if ((addr == 0x260) && !hyundai_ev_gas_signal && !hyundai_hybrid_gas_signal && !hyundai_fcev_gas_signal) {
      gas_pressed = (GET_BYTE(to_push, 7) >> 6) != 0U;
    } else {
    }

    // sample wheel speed, averaging opposite corners
    if (addr == 0x386) {
      uint32_t front_left_speed = GET_BYTES(to_push, 0, 2) & 0x3FFFU;
      uint32_t rear_right_speed = GET_BYTES(to_push, 6, 2) & 0x3FFFU;
      vehicle_moving = (front_left_speed > HYUNDAI_STANDSTILL_THRSLD) || (rear_right_speed > HYUNDAI_STANDSTILL_THRSLD);
    }

    if (addr == 0x394) {
      brake_pressed = ((GET_BYTE(to_push, 5) >> 5U) & 0x3U) == 0x2U;
    }

    // HDA2 cars have the car's own LKAS11 and LFAHDA_MFC on this bus
    bool stock_ecu_detected = !hyundai_canfd_hda2 && ((addr == 0x340) || ((hyundai_can_refresh_msgs || hyundai_can_canfd_blended) && (addr == 0x485)));

    // If openpilot is controlling longitudinal we need to ensure the radar is turned off
    // Enforce by checking we don't see SCC12
    if (hyundai_longitudinal && (addr == 0x421)) {
      stock_ecu_detected = true;
    }
    // on camera SCC cars, ensure the camera's other blocked messages stay blocked too
    if (hyundai_longitudinal && hyundai_camera_scc) {
      stock_ecu_detected = stock_ecu_detected || (addr == 0x389) || (addr == 0x420) || (addr == 0x485) || (addr == 0x50A);
    }
    generic_rx_checks(stock_ecu_detected);
  }

  if (hyundai_canfd_hda2 && (bus == 0)) {
    generic_rx_checks((addr == 0x50) || (addr == 0x2A4));
  }

  // ensure the car's MDPS status stays blocked from the camera
  if (hyundai_send_mdps12 && (bus == 2)) {
    generic_rx_checks(addr == 0x251);
  }
}

static bool hyundai_tx_hook(const CANPacket_t *to_send) {
  bool tx = true;
  int addr = GET_ADDR(to_send);

  // FCA11: Block any potential actuation
  if (addr == 0x38D) {
    int CR_VSM_DecCmd = GET_BYTE(to_send, 1);
    bool FCA_CmdAct = GET_BIT(to_send, 20U);
    bool CF_VSM_DecCmdAct = GET_BIT(to_send, 31U);

    if ((CR_VSM_DecCmd != 0) || FCA_CmdAct || CF_VSM_DecCmdAct) {
      tx = false;
    }
  }

  // ACCEL: safety check
  if (addr == 0x421) {
    int desired_accel_raw = (((GET_BYTE(to_send, 4) & 0x7U) << 8) | GET_BYTE(to_send, 3)) - 1023U;
    int desired_accel_val = ((GET_BYTE(to_send, 5) << 3) | (GET_BYTE(to_send, 4) >> 5)) - 1023U;

    int aeb_decel_cmd = GET_BYTE(to_send, 2);
    bool aeb_req = GET_BIT(to_send, 54U);
    bool aeb_stop_req = GET_BIT(to_send, 55U);

    bool violation = false;

    violation |= longitudinal_accel_checks(desired_accel_raw, HYUNDAI_LONG_LIMITS);
    violation |= longitudinal_accel_checks(desired_accel_val, HYUNDAI_LONG_LIMITS);
    violation |= (aeb_decel_cmd != 0);
    violation |= aeb_req;
    violation |= aeb_stop_req;

    if (violation) {
      tx = false;
    }
  }

  // LKA STEER: safety check
  if (addr == (hyundai_canfd_hda2 ? 0x50 : 0x340)) {
    int desired_torque = ((hyundai_canfd_hda2 ? (GET_BYTES(to_send, 5, 2) >> 1) : (GET_BYTES(to_send, 0, 4) >> 16)) & 0x7ffU) - 1024U;
    bool steer_req = GET_BIT(to_send, hyundai_canfd_hda2 ? 52U : 27U);

    const SteeringLimits limits = hyundai_alt_limits ? HYUNDAI_STEERING_LIMITS_ALT : HYUNDAI_STEERING_LIMITS;
    if (steer_torque_cmd_checks(desired_torque, steer_req, limits)) {
      tx = false;
    }
  }

  // UDS: Only tester present ("\x02\x3E\x80\x00\x00\x00\x00\x00") allowed on diagnostics address
  if (addr == 0x7D0) {
    if ((GET_BYTES(to_send, 0, 4) != 0x00803E02U) || (GET_BYTES(to_send, 4, 4) != 0x0U)) {
      tx = false;
    }
  }

  // BUTTONS: used for resume spamming and cruise cancellation
  if ((addr == 0x4F1) && !hyundai_longitudinal) {
    int button = GET_BYTE(to_send, 0) & 0x7U;

    bool allowed_resume = (button == 1) && controls_allowed;
    bool allowed_cancel = (button == 4) && cruise_engaged_prev;
    if (!(allowed_resume || allowed_cancel)) {
      tx = false;
    }
  }

  return tx;
}

static int hyundai_fwd_hook(int bus_num, int addr) {

  int bus_fwd = -1;

  // forward cam to ccan and viceversa, except lkas cmd
  if (bus_num == 0) {
    // the camera gets our MDPS status
    bool is_mdps_msg = (addr == 0x251) && hyundai_send_mdps12;
    if (!is_mdps_msg) {
      bus_fwd = 2;
    }
  }

  if (bus_num == 2) {
    // Stock LKAS11 messages, or LKAS on HDA2 cars
    bool is_lkas_11 = (addr == (hyundai_canfd_hda2 ? 0x50 : 0x340));
    // LFA and HDA cluster icons, or the lane lines for the ADAS ECU on HDA2 cars
    bool is_lfahda_mfc = (addr == (hyundai_canfd_hda2 ? 0x2A4 : 0x485));
    // Stock SCC messages, blocking when doing openpilot longitudinal on camera SCC cars
    bool is_scc_msg = (addr == 0x420) || (addr == 0x421) || (addr == 0x50A) || (addr == 0x389);

    bool block_msg = is_lkas_11 || is_lfahda_mfc || (is_scc_msg && hyundai_longitudinal && hyundai_camera_scc);
    if (!block_msg) {
      bus_fwd = 0;
    }
  }

  return bus_fwd;
}

static safety_config hyundai_init(uint16_t param) {
  hyundai_common_init(param);
  hyundai_legacy = false;
  hyundai_canfd_hda2 = hyundai_canfd_hda2 && hyundai_can_canfd_blended;
  hyundai_send_mdps12 = GET_FLAG(param, HYUNDAI_PARAM_SEND_MDPS12) && !hyundai_camera_scc && !hyundai_can_canfd_blended && !hyundai_longitudinal;

  safety_config ret;
  if (hyundai_can_canfd_blended) {
    // no longitudinal control yet
    hyundai_longitudinal = false;
    if (hyundai_canfd_hda2) {
      ret = BUILD_SAFETY_CFG(hyundai_can_canfd_blended_hda2_rx_checks, HYUNDAI_CAN_CANFD_BLENDED_HDA2_TX_MSGS);
    } else {
      ret = BUILD_SAFETY_CFG(hyundai_can_canfd_blended_rx_checks, HYUNDAI_CAN_CANFD_BLENDED_TX_MSGS);
    }
  } else if (hyundai_longitudinal) {
    if (hyundai_camera_scc) {
      SET_TX_MSGS(HYUNDAI_CAMERA_SCC_LONG_TX_MSGS, ret);
    } else {
      SET_TX_MSGS(HYUNDAI_LONG_TX_MSGS, ret);
    }
    if (hyundai_fcev_gas_signal) {
      SET_RX_CHECKS(hyundai_fcev_long_rx_checks, ret);
    } else {
      SET_RX_CHECKS(hyundai_long_rx_checks, ret);
    }
  } else if (hyundai_camera_scc) {
    SET_RX_CHECKS(hyundai_cam_scc_rx_checks, ret);
    if (hyundai_can_refresh_msgs) {
      SET_TX_MSGS(HYUNDAI_CAMERA_SCC_REFRESH_TX_MSGS, ret);
    } else {
      SET_TX_MSGS(HYUNDAI_CAMERA_SCC_TX_MSGS, ret);
    }
  } else {
    if (hyundai_send_mdps12) {
      SET_TX_MSGS(HYUNDAI_SEND_MDPS12_TX_MSGS, ret);
    } else {
      SET_TX_MSGS(HYUNDAI_TX_MSGS, ret);
    }
    if (hyundai_fcev_gas_signal) {
      SET_RX_CHECKS(hyundai_fcev_rx_checks, ret);
    } else {
      SET_RX_CHECKS(hyundai_rx_checks, ret);
    }
  }
  return ret;
}

static safety_config hyundai_legacy_init(uint16_t param) {
  hyundai_common_init(param);
  hyundai_legacy = true;
  hyundai_longitudinal = false;
  hyundai_camera_scc = false;
  hyundai_can_canfd_blended = false;
  hyundai_canfd_hda2 = false;
  hyundai_send_mdps12 = false;
  return BUILD_SAFETY_CFG(hyundai_legacy_rx_checks, HYUNDAI_TX_MSGS);
}

const safety_hooks hyundai_hooks = {
  .init = hyundai_init,
  .rx = hyundai_rx_hook,
  .tx = hyundai_tx_hook,
  .fwd = hyundai_fwd_hook,
  .get_counter = hyundai_get_counter,
  .get_checksum = hyundai_get_checksum,
  .compute_checksum = hyundai_compute_checksum,
};

const safety_hooks hyundai_legacy_hooks = {
  .init = hyundai_legacy_init,
  .rx = hyundai_rx_hook,
  .tx = hyundai_tx_hook,
  .fwd = hyundai_fwd_hook,
  .get_counter = hyundai_get_counter,
  .get_checksum = hyundai_get_checksum,
  .compute_checksum = hyundai_compute_checksum,
};
