#include "safety_hyundai_common.h"

const CanMsg HYUNDAI_CANFD_HDA2_TX_MSGS[] = {
  {0x50, 0, 16},  // LKAS
  {0x1CF, 1, 8},  // CRUISE_BUTTON
  {0x2A4, 0, 24}, // CAM_0x2A4
};

const CanMsg HYUNDAI_CANFD_HDA2_ALT_STEERING_TX_MSGS[] = {
  {0x110, 0, 32}, // LKAS_ALT
  {0x1CF, 1, 8},  // CRUISE_BUTTON
  {0x362, 0, 32}, // CAM_0x362
};

const CanMsg HYUNDAI_CANFD_HDA2_ALT_BUTTONS_TX_MSGS[] = {
  {0x50, 0, 16},  // LKAS
  {0x1AA, 1, 16}, // CRUISE_BUTTONS_ALT
  {0x2A4, 0, 24}, // CAM_0x2A4
};

const CanMsg HYUNDAI_CANFD_HDA2_ALT_BUTTONS_ALT_STEERING_TX_MSGS[] = {
  {0x110, 0, 32}, // LKAS_ALT
  {0x1AA, 1, 16}, // CRUISE_BUTTONS_ALT
  {0x362, 0, 32}, // CAM_0x362
};

const CanMsg HYUNDAI_CANFD_HDA2_LONG_TX_MSGS[] = {
  {0x50, 0, 16},  // LKAS
  {0x1CF, 1, 8},  // CRUISE_BUTTON
  {0x2A4, 0, 24}, // CAM_0x2A4
  {0x51, 0, 32},  // ADRV_0x51
  {0x730, 1, 8},  // tester present for ADAS ECU disable
  {0x12A, 1, 16}, // LFA
  {0x160, 1, 16}, // ADRV_0x160
  {0x1E0, 1, 16}, // LFAHDA_CLUSTER
  {0x1A0, 1, 32}, // CRUISE_INFO
  {0x1EA, 1, 32}, // ADRV_0x1ea
  {0x200, 1, 8},  // ADRV_0x200
  {0x345, 1, 8},  // ADRV_0x345
  {0x1DA, 1, 32}, // ADRV_0x1da
};

const CanMsg HYUNDAI_CANFD_HDA1_TX_MSGS[] = {
  {0x12A, 0, 16}, // LFA
  {0x1A0, 0, 32}, // CRUISE_INFO
  {0x1CF, 2, 8},  // CRUISE_BUTTON
  {0x1E0, 0, 16}, // LFAHDA_CLUSTER
};

// ccNC: the camera's cluster HUD is replaced, and the camera gets the MDPS status with the torque interface idle
const CanMsg HYUNDAI_CANFD_HDA1_CCNC_TX_MSGS[] = {
  {0x12A, 0, 16}, // LFA
  {0x1A0, 0, 32}, // CRUISE_INFO
  {0x1CF, 2, 8},  // CRUISE_BUTTON
  {0x1E0, 0, 16}, // LFAHDA_CLUSTER
  {0x161, 0, 32}, // CCNC_0x161
  {0x162, 0, 32}, // CCNC_0x162
  {0xEA, 2, 24},  // MDPS
};

// ccNC steered by angle: the camera's LFA goes through, since openpilot steers with LFA_ALT and LFA has the camera's hands-off warnings
const CanMsg HYUNDAI_CANFD_HDA1_CCNC_LFA_ALT_TX_MSGS[] = {
  {0xCB, 0, 24},  // LFA_ALT
  {0x1A0, 0, 32}, // CRUISE_INFO
  {0x1CF, 2, 8},  // CRUISE_BUTTON
  {0x161, 0, 32}, // CCNC_0x161
  {0x162, 0, 32}, // CCNC_0x162
  {0xEA, 2, 24},  // MDPS
};

const CanMsg HYUNDAI_CANFD_HDA1_LONG_TX_MSGS[] = {
  {0x12A, 0, 16}, // LFA
  {0x1A0, 0, 32}, // CRUISE_INFO
  {0x1CF, 2, 8},  // CRUISE_BUTTON
  {0x1E0, 0, 16}, // LFAHDA_CLUSTER
  {0x160, 0, 16}, // ADRV_0x160
  {0x7D0, 0, 8},  // tester present for radar ECU disable
};


// *** Addresses checked in rx hook ***
// Only the powertrain's gas message is checked: EV ACCELERATOR (0x35), HYBRID ACCELERATOR_ALT (0x105),
// ICE ACCELERATOR_BRAKE_ALT (0x100). Some ICE cars also send an invalid 0x105
#define HYUNDAI_CANFD_COMMON_RX_CHECKS(pt_bus, gas_addr)                                                                    \
  {.msg = {{(gas_addr), (pt_bus), 32, .check_checksum = true, .max_counter = 0xffU, .frequency = 100U}, { 0 }, { 0 }}},     \
  {.msg = {{0x175, (pt_bus), 24, .check_checksum = true, .max_counter = 0xffU, .frequency = 50U}, { 0 }, { 0 }}},  \
  {.msg = {{0xa0, (pt_bus), 24, .check_checksum = true, .max_counter = 0xffU, .frequency = 100U}, { 0 }, { 0 }}},   \
  {.msg = {{0xea, (pt_bus), 24, .check_checksum = true, .max_counter = 0xffU, .frequency = 100U}, { 0 }, { 0 }}},   \

#define HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(pt_bus)                                                                            \
  {.msg = {{0x1cf, (pt_bus), 8, .check_checksum = false, .max_counter = 0xfU, .frequency = 50U}, { 0 }, { 0 }}}, \

#define HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(pt_bus)                                                                            \
  {.msg = {{0x1aa, (pt_bus), 16, .check_checksum = false, .max_counter = 0xffU, .frequency = 50U}, { 0 }, { 0 }}},   \

// SCC_CONTROL (from ADAS unit or camera)
#define HYUNDAI_CANFD_SCC_ADDR_CHECK(scc_bus)                                                                                 \
  {.msg = {{0x1a0, (scc_bus), 32, .check_checksum = true, .max_counter = 0xffU, .frequency = 50U}, { 0 }, { 0 }}}, \

// RX check tables have one row per powertrain, indexed by hyundai_canfd_gas_rx_index()
#define HYUNDAI_CANFD_EV_GAS_ADDR 0x35
#define HYUNDAI_CANFD_HYBRID_GAS_ADDR 0x105
#define HYUNDAI_CANFD_ICE_GAS_ADDR 0x100
#define HYUNDAI_CANFD_GAS_RX_ROWS 3
#define HYUNDAI_CANFD_BUTTONS_RX_CHECKS_LEN 5
#define HYUNDAI_CANFD_SCC_RX_CHECKS_LEN 6


// *** Non-HDA2 checks ***
// Camera sends SCC messages on HDA1.
// Both button messages exist on some platforms, so we ensure we track the correct one using flag
RxCheck hyundai_canfd_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_SCC_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(2)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(2)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(2)},
};
RxCheck hyundai_canfd_alt_buttons_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_SCC_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(2)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(2)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(2)},
};

// Longitudinal checks for HDA1
RxCheck hyundai_canfd_long_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_BUTTONS_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0)},
};
RxCheck hyundai_canfd_long_alt_buttons_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_BUTTONS_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0)},
};

// Radar sends SCC messages on these cars instead of camera
RxCheck hyundai_canfd_radar_scc_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_SCC_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(0)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(0)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(0)},
};
RxCheck hyundai_canfd_radar_scc_alt_buttons_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_SCC_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(0)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(0)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(0, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(0) HYUNDAI_CANFD_SCC_ADDR_CHECK(0)},
};


// *** HDA2 checks ***
// E-CAN is on bus 1, ADAS unit sends SCC messages on HDA2.
RxCheck hyundai_canfd_hda2_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_SCC_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(1) HYUNDAI_CANFD_SCC_ADDR_CHECK(1)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(1) HYUNDAI_CANFD_SCC_ADDR_CHECK(1)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(1) HYUNDAI_CANFD_SCC_ADDR_CHECK(1)},
};
RxCheck hyundai_canfd_hda2_alt_buttons_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_SCC_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(1) HYUNDAI_CANFD_SCC_ADDR_CHECK(1)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(1) HYUNDAI_CANFD_SCC_ADDR_CHECK(1)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_ALT_BUTTONS_ADDR_CHECK(1) HYUNDAI_CANFD_SCC_ADDR_CHECK(1)},
};
RxCheck hyundai_canfd_hda2_long_rx_checks[HYUNDAI_CANFD_GAS_RX_ROWS][HYUNDAI_CANFD_BUTTONS_RX_CHECKS_LEN] = {
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_EV_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(1)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_HYBRID_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(1)},
  {HYUNDAI_CANFD_COMMON_RX_CHECKS(1, HYUNDAI_CANFD_ICE_GAS_ADDR) HYUNDAI_CANFD_BUTTONS_ADDR_CHECK(1)},
};



const int HYUNDAI_PARAM_CANFD_ALT_BUTTONS = 32;
const int HYUNDAI_PARAM_CANFD_HDA2_ALT_STEERING = 128;
const int HYUNDAI_PARAM_CANFD_CCNC = 2048;
const int HYUNDAI_PARAM_CANFD_ANGLE_STEERING = 8192;

// FrogPilot variables
const int HYUNDAI_PARAM_CANFD_TACO_TORQUE_HACK = 16384;

bool hyundai_canfd_alt_buttons = false;
bool hyundai_canfd_hda2_alt_steering = false;
bool hyundai_canfd_ccnc = false;
bool hyundai_canfd_angle_steering = false;
bool hyundai_canfd_lfa_alt_steering = false;

// FrogPilot variables
bool hyundai_canfd_taco_torque_hack = false;


int hyundai_canfd_hda2_get_lkas_addr(void) {
  return hyundai_canfd_hda2_alt_steering ? 0x110 : 0x50;
}

static int hyundai_canfd_hda1_get_lfa_addr(void) {
  return hyundai_canfd_lfa_alt_steering ? 0xcb : 0x12a;
}

static int hyundai_canfd_gas_rx_index(void) {
  int index;
  if (hyundai_ev_gas_signal) {
    index = 0;
  } else if (hyundai_hybrid_gas_signal) {
    index = 1;
  } else {
    index = 2;  // ICE
  }
  return index;
}

static uint8_t hyundai_canfd_get_counter(const CANPacket_t *to_push) {
  uint8_t ret = 0;
  if (GET_LEN(to_push) == 8U) {
    ret = GET_BYTE(to_push, 1) >> 4;
  } else {
    ret = GET_BYTE(to_push, 2);
  }
  return ret;
}

static uint32_t hyundai_canfd_get_checksum(const CANPacket_t *to_push) {
  uint32_t chksum = GET_BYTE(to_push, 0) | (GET_BYTE(to_push, 1) << 8);
  return chksum;
}

static void hyundai_canfd_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  const int pt_bus = hyundai_canfd_hda2 ? 1 : 0;
  const int scc_bus = hyundai_camera_scc ? 2 : pt_bus;

  if (bus == pt_bus) {
    // driver torque and steering angle
    if (addr == 0xea) {
      int torque_driver_new = ((GET_BYTE(to_push, 11) & 0x1fU) << 8U) | GET_BYTE(to_push, 10);
      torque_driver_new -= 4095;
      update_sample(&torque_driver, torque_driver_new);

      int angle_meas_new = GET_BYTES(to_push, 16, 2);
      angle_meas_new = to_signed(angle_meas_new, 16);
      update_sample(&angle_meas, angle_meas_new);
    }

    // cruise buttons
    const int button_addr = hyundai_canfd_alt_buttons ? 0x1aa : 0x1cf;
    if (addr == button_addr) {
      bool main_button = false;
      int cruise_button = 0;
      if (addr == 0x1cf) {
        cruise_button = GET_BYTE(to_push, 2) & 0x7U;
        main_button = GET_BIT(to_push, 19U);
      } else {
        cruise_button = (GET_BYTE(to_push, 4) >> 4) & 0x7U;
        main_button = GET_BIT(to_push, 34U);
      }
      hyundai_common_cruise_buttons_check(cruise_button, main_button);
    }

    // gas press, different for EV, hybrid, and ICE models
    if ((addr == 0x35) && hyundai_ev_gas_signal) {
      gas_pressed = GET_BYTE(to_push, 5) != 0U;
    } else if ((addr == 0x105) && hyundai_hybrid_gas_signal) {
      gas_pressed = GET_BIT(to_push, 103U) || (GET_BYTE(to_push, 13) != 0U) || GET_BIT(to_push, 112U);
    } else if ((addr == 0x100) && !hyundai_ev_gas_signal && !hyundai_hybrid_gas_signal) {
      gas_pressed = GET_BIT(to_push, 176U);
    } else {
    }

    // brake press
    if (addr == 0x175) {
      brake_pressed = GET_BIT(to_push, 81U);
    }

    // vehicle moving and speed
    if (addr == 0xa0) {
      uint32_t fl = GET_BYTES(to_push, 8, 2) & 0x3FFFU;
      uint32_t fr = GET_BYTES(to_push, 10, 2) & 0x3FFFU;
      uint32_t rl = GET_BYTES(to_push, 12, 2) & 0x3FFFU;
      uint32_t rr = GET_BYTES(to_push, 14, 2) & 0x3FFFU;
      vehicle_moving = (fl > HYUNDAI_STANDSTILL_THRSLD) || (fr > HYUNDAI_STANDSTILL_THRSLD) ||
                       (rl > HYUNDAI_STANDSTILL_THRSLD) || (rr > HYUNDAI_STANDSTILL_THRSLD);

      UPDATE_VEHICLE_SPEED((fl + fr + rl + rr) / 4.0 * 0.03125 / 3.6);
    }
  }

  if (bus == scc_bus) {
    // cruise state
    if ((addr == 0x1a0) && !hyundai_longitudinal) {
      // 1=enabled, 2=driver override
      int cruise_status = ((GET_BYTE(to_push, 8) >> 4) & 0x7U);
      bool cruise_engaged = (cruise_status == 1) || (cruise_status == 2);
      hyundai_common_cruise_state_check(cruise_engaged);
    }
  }

  const int steer_addr = hyundai_canfd_hda2 ? hyundai_canfd_hda2_get_lkas_addr() : hyundai_canfd_hda1_get_lfa_addr();
  bool stock_ecu_detected = (addr == steer_addr) && (bus == 0);
  if (hyundai_longitudinal) {
    // on HDA2, ensure ADRV ECU is still knocked out
    // on others, ensure accel msg is blocked from camera
    const int stock_scc_bus = hyundai_canfd_hda2 ? 1 : 0;
    stock_ecu_detected = stock_ecu_detected || ((addr == 0x1a0) && (bus == stock_scc_bus));

    // on radar SCC cars, ensure the radar's FCA light and the camera's HUD icons stay blocked too
    if (!hyundai_canfd_hda2 && !hyundai_camera_scc) {
      stock_ecu_detected = stock_ecu_detected || (((addr == 0x160) || (addr == 0x1e0)) && (bus == 0));
    }
  }
  if (hyundai_canfd_ccnc) {
    // on ccNC cars, ensure the camera's HUD and the MDPS status it gets stay blocked too
    const bool lfahda_detected = (addr == 0x1e0) && !hyundai_canfd_lfa_alt_steering;
    stock_ecu_detected = stock_ecu_detected || (((addr == 0x161) || (addr == 0x162) || lfahda_detected) && (bus == 0)) ||
                         ((addr == 0xea) && (bus == 2));
  }
  generic_rx_checks(stock_ecu_detected);

}

static bool hyundai_canfd_angle_cmd_checks(int desired_angle, int angle_active, int torque_reduction_gain, bool other_violation,
                                           const SteeringLimits limits) {
  // NOTE: based off the 2025 Kia EV6 GT. No car with CANFD_ANGLE_STEERING turns more at the same angle
  // referenced also at get_safety_CP() in carcontroller.py
  const AngleSteeringParams HYUNDAI_CANFD_STEERING_PARAMS = {
    .slip_factor = -0.0005783730839009462,  // calc_slip_factor(VM)
    .steer_ratio = 12.56,
    .wheelbase = 2.90,
  };

  // 1: off, 2: on
  const bool steer_angle_req = (angle_active == 2);
  const bool active_violation = !steer_angle_req && (angle_active != 1);

  // how much of its torque the MDPS uses to follow the angle, above 250 is reserved
  const int max_torque_reduction_gain = steer_angle_req ? 250 : 0;
  const bool gain_violation = torque_reduction_gain > max_torque_reduction_gain;

  bool violation = active_violation || gain_violation || other_violation;
  if (violation) {
    // like the shared check, a command blocked here resets the last angle to the measured one
    desired_angle_last = CLAMP(angle_meas.values[0], -limits.max_angle, limits.max_angle);
  } else {
    violation = steer_angle_cmd_checks_vm(desired_angle, steer_angle_req, limits, HYUNDAI_CANFD_STEERING_PARAMS);
  }

  return violation;
}

static bool hyundai_canfd_tx_hook(const CANPacket_t *to_send) {
  // cars with the alt limits turn significantly more for the same torque
  const SteeringLimits HYUNDAI_CANFD_STEERING_LIMITS = {
    .max_steer = hyundai_alt_limits_2 ? 170 : 270,
    .max_rt_delta = 112,
    .max_rt_interval = 250000,
    .max_rate_up = 2,
    .max_rate_down = hyundai_alt_limits_2 ? 2 : 3,
    .driver_torque_allowance = 250,
    .driver_torque_factor = 2,
    .type = TorqueDriverLimited,

    // the EPS faults when the steering angle is above a certain threshold for too long. to prevent this,
    // we allow setting torque actuation bit to 0 while maintaining the requested torque value for two consecutive frames
    .min_valid_request_frames = 89,
    .max_invalid_request_frames = 2,
    .min_valid_request_rt_interval = 810000,  // 810ms; a ~10% buffer on cutting every 90 frames
    .has_steer_req_tolerance = true,
  };

  const SteeringLimits HYUNDAI_CANFD_ANGLE_STEERING_LIMITS = {
    .max_angle = 1767,
    .angle_deg_to_can = 10,
    .frequency = 100U,
  };

  // the most the ADAS ECU sends the MDPS in the same message on the HDA2 cars
  const SteeringLimits HYUNDAI_CANFD_LFA_ALT_STEERING_LIMITS = {
    .max_angle = 1199,
    .angle_deg_to_can = 10,
    .frequency = 100U,
  };

  bool tx = true;
  int addr = GET_ADDR(to_send);

  // steering
  const int steer_addr = (hyundai_canfd_hda2 && !hyundai_longitudinal) ? hyundai_canfd_hda2_get_lkas_addr() : 0x12a;
  if (addr == steer_addr) {
    int desired_torque = (((GET_BYTE(to_send, 6) & 0xFU) << 7U) | (GET_BYTE(to_send, 5) >> 1U)) - 1024U;
    bool steer_req = GET_BIT(to_send, 52U);
    bool violation = false;

    if (hyundai_canfd_angle_steering) {
      int desired_angle = GET_BYTES(to_send, 10, 2) >> 2;
      desired_angle = to_signed(desired_angle, 14);
      const int angle_active = (GET_BYTE(to_send, 9) >> 4) & 0x3U;
      const int torque_reduction_gain = GET_BYTE(to_send, 12);

      // no torque request beside the angle
      const bool torque_violation = steer_req || (desired_torque != 0);

      violation = hyundai_canfd_angle_cmd_checks(desired_angle, angle_active, torque_reduction_gain, torque_violation, HYUNDAI_CANFD_ANGLE_STEERING_LIMITS);
    // FrogPilot variables
    } else if (hyundai_canfd_taco_torque_hack) {
      const float HYUNDAI_CANFD_TACO_TORQUE_HACK_LOW_SPEED = 13.0;  // m/s, 2 above where openpilot lowers its own limits

      // the average of all four wheels, like openpilot, so the two agree on the speed when one wheel spins
      const bool low_speed = (vehicle_speed.values[0] / VEHICLE_SPEED_FACTOR) < HYUNDAI_CANFD_TACO_TORQUE_HACK_LOW_SPEED;

      const SteeringLimits HYUNDAI_CANFD_TACO_TORQUE_HACK_STEERING_LIMITS = {
        .max_steer = low_speed ? 384 : 330,
        .max_rt_delta = low_speed ? 375 : 112,
        .max_rt_interval = HYUNDAI_CANFD_STEERING_LIMITS.max_rt_interval,
        .max_rate_up = low_speed ? 10 : 2,
        .max_rate_down = 3,
        .driver_torque_allowance = 350,
        .driver_torque_factor = HYUNDAI_CANFD_STEERING_LIMITS.driver_torque_factor,
        .type = HYUNDAI_CANFD_STEERING_LIMITS.type,

        .min_valid_request_frames = HYUNDAI_CANFD_STEERING_LIMITS.min_valid_request_frames,
        .max_invalid_request_frames = HYUNDAI_CANFD_STEERING_LIMITS.max_invalid_request_frames,
        .min_valid_request_rt_interval = HYUNDAI_CANFD_STEERING_LIMITS.min_valid_request_rt_interval,
        .has_steer_req_tolerance = HYUNDAI_CANFD_STEERING_LIMITS.has_steer_req_tolerance,
      };

      violation = steer_torque_cmd_checks(desired_torque, steer_req, HYUNDAI_CANFD_TACO_TORQUE_HACK_STEERING_LIMITS);
    } else {
      violation = steer_torque_cmd_checks(desired_torque, steer_req, HYUNDAI_CANFD_STEERING_LIMITS);
    }

    if (violation) {
      tx = false;
    }
  }

  // steering angle sent straight to the MDPS, only on the cars with LFA_ALT in their TX messages
  if ((addr == 0xcb) && hyundai_canfd_lfa_alt_steering) {
    int desired_angle = GET_BYTES(to_send, 4, 2) & 0x3FFFU;
    desired_angle = to_signed(desired_angle, 14);
    const int angle_active = GET_BYTE(to_send, 3) >> 4;
    const int torque_reduction_gain = GET_BYTE(to_send, 6);

    // with no ADAS ECU to cap it, and the shared check only caps it while not steering
    const bool max_angle_violation = max_limit_check(desired_angle, HYUNDAI_CANFD_LFA_ALT_STEERING_LIMITS.max_angle,
                                                     -HYUNDAI_CANFD_LFA_ALT_STEERING_LIMITS.max_angle);

    // the other angle interface and FCA's emergency steering have to stay off
    const bool other_steering_violation = ((GET_BYTE(to_send, 3) & 0xFU) != 0U) || (GET_BYTE(to_send, 7) != 0U) || (GET_BYTE(to_send, 8) != 0U);

    if (hyundai_canfd_angle_cmd_checks(desired_angle, angle_active, torque_reduction_gain, max_angle_violation || other_steering_violation,
                                       HYUNDAI_CANFD_LFA_ALT_STEERING_LIMITS)) {
      tx = false;
    }
  }

  // cruise buttons check
  if ((addr == 0x1cf) || (addr == 0x1aa)) {
    int button = 0;
    if (addr == 0x1cf) {
      button = GET_BYTE(to_send, 2) & 0x7U;
    } else {
      button = (GET_BYTE(to_send, 4) >> 4) & 0x7U;
    }
    bool is_cancel = (button == HYUNDAI_BTN_CANCEL);
    bool is_resume = (button == HYUNDAI_BTN_RESUME);

    bool allowed = (is_cancel && cruise_engaged_prev) || (is_resume && controls_allowed);
    if (!allowed) {
      tx = false;
    }
  }

  // UDS: only tester present ("\x02\x3E\x80\x00\x00\x00\x00\x00") allowed on diagnostics address
  if (((addr == 0x730) && hyundai_canfd_hda2) || ((addr == 0x7D0) && !hyundai_camera_scc)) {
    if ((GET_BYTES(to_send, 0, 4) != 0x00803E02U) || (GET_BYTES(to_send, 4, 4) != 0x0U)) {
      tx = false;
    }
  }

  // ACCEL: safety check
  if (addr == 0x1a0) {
    int desired_accel_raw = (((GET_BYTE(to_send, 17) & 0x7U) << 8) | GET_BYTE(to_send, 16)) - 1023U;
    int desired_accel_val = ((GET_BYTE(to_send, 18) << 4) | (GET_BYTE(to_send, 17) >> 4)) - 1023U;

    bool violation = false;

    if (hyundai_longitudinal) {
      violation |= longitudinal_accel_checks(desired_accel_raw, HYUNDAI_LONG_LIMITS);
      violation |= longitudinal_accel_checks(desired_accel_val, HYUNDAI_LONG_LIMITS);
    } else {
      // only used to cancel on here
      const int acc_mode = (GET_BYTE(to_send, 8) >> 4) & 0x7U;
      if (acc_mode != 4) {
        violation = true;
      }

      if ((desired_accel_raw != 0) || (desired_accel_val != 0)) {
        violation = true;
      }
    }

    if (violation) {
      tx = false;
    }
  }

  return tx;
}

static int hyundai_canfd_fwd_hook(int bus_num, int addr) {
  int bus_fwd = -1;

  if (bus_num == 0) {
    // the camera gets our MDPS status on ccNC cars
    bool is_mdps_msg = (addr == 0xea) && hyundai_canfd_ccnc;
    if (!is_mdps_msg) {
      bus_fwd = 2;
    }
  }
  if (bus_num == 2) {
    // LKAS for HDA2, LFA for HDA1
    int hda2_lfa_block_addr = hyundai_canfd_hda2_alt_steering ? 0x362 : 0x2a4;
    bool is_lkas_msg = ((addr == hyundai_canfd_hda2_get_lkas_addr()) || (addr == hda2_lfa_block_addr)) && hyundai_canfd_hda2;
    bool is_lfa_msg = ((addr == hyundai_canfd_hda1_get_lfa_addr()) && !hyundai_canfd_hda2);

    // HUD icons
    bool is_lfahda_msg = ((addr == 0x1e0) && !hyundai_canfd_hda2 && !hyundai_canfd_lfa_alt_steering);
    bool is_ccnc_msg = ((addr == 0x161) || (addr == 0x162)) && hyundai_canfd_ccnc;

    // CRUISE_INFO for non-HDA2, we send our own longitudinal commands. ADRV_0x160 for radar SCC cars, to show FCA light
    bool is_scc_msg = (((addr == 0x1a0) || ((addr == 0x160) && !hyundai_camera_scc)) && hyundai_longitudinal && !hyundai_canfd_hda2);

    bool block_msg = is_lkas_msg || is_lfa_msg || is_lfahda_msg || is_ccnc_msg || is_scc_msg;
    if (!block_msg) {
      bus_fwd = 0;
    }
  }

  return bus_fwd;
}

static safety_config hyundai_canfd_init(uint16_t param) {
  hyundai_common_init(param);

  gen_crc_lookup_table_16(0x1021, hyundai_canfd_crc_lut);
  hyundai_canfd_alt_buttons = GET_FLAG(param, HYUNDAI_PARAM_CANFD_ALT_BUTTONS);
  hyundai_canfd_hda2_alt_steering = GET_FLAG(param, HYUNDAI_PARAM_CANFD_HDA2_ALT_STEERING);
  hyundai_canfd_ccnc = GET_FLAG(param, HYUNDAI_PARAM_CANFD_CCNC) && hyundai_camera_scc && !hyundai_canfd_hda2 && !hyundai_longitudinal;
  hyundai_canfd_angle_steering = GET_FLAG(param, HYUNDAI_PARAM_CANFD_ANGLE_STEERING);
  hyundai_canfd_lfa_alt_steering = hyundai_canfd_ccnc && hyundai_canfd_angle_steering;

  const int gas = hyundai_canfd_gas_rx_index();
  safety_config ret;
  if (hyundai_longitudinal) {
    if (hyundai_canfd_hda2) {
      ret = BUILD_SAFETY_CFG(hyundai_canfd_hda2_long_rx_checks[gas], HYUNDAI_CANFD_HDA2_LONG_TX_MSGS);
    } else {
      if (hyundai_canfd_alt_buttons) {
        SET_RX_CHECKS(hyundai_canfd_long_alt_buttons_rx_checks[gas], ret);
      } else {
        SET_RX_CHECKS(hyundai_canfd_long_rx_checks[gas], ret);
      }
      if (hyundai_camera_scc) {
        SET_TX_MSGS(HYUNDAI_CANFD_HDA1_TX_MSGS, ret);
      } else {
        SET_TX_MSGS(HYUNDAI_CANFD_HDA1_LONG_TX_MSGS, ret);
      }
    }
  } else {
    if (hyundai_canfd_hda2 && hyundai_canfd_alt_buttons) {
      SET_RX_CHECKS(hyundai_canfd_hda2_alt_buttons_rx_checks[gas], ret);
      if (hyundai_canfd_hda2_alt_steering) {
        SET_TX_MSGS(HYUNDAI_CANFD_HDA2_ALT_BUTTONS_ALT_STEERING_TX_MSGS, ret);
      } else {
        SET_TX_MSGS(HYUNDAI_CANFD_HDA2_ALT_BUTTONS_TX_MSGS, ret);
      }
    } else if (hyundai_canfd_hda2) {
      ret = hyundai_canfd_hda2_alt_steering ? BUILD_SAFETY_CFG(hyundai_canfd_hda2_rx_checks[gas], HYUNDAI_CANFD_HDA2_ALT_STEERING_TX_MSGS) : \
                                              BUILD_SAFETY_CFG(hyundai_canfd_hda2_rx_checks[gas], HYUNDAI_CANFD_HDA2_TX_MSGS);
    } else if (!hyundai_camera_scc) {
      ret = hyundai_canfd_alt_buttons ? BUILD_SAFETY_CFG(hyundai_canfd_radar_scc_alt_buttons_rx_checks[gas], HYUNDAI_CANFD_HDA1_TX_MSGS) : \
                                        BUILD_SAFETY_CFG(hyundai_canfd_radar_scc_rx_checks[gas], HYUNDAI_CANFD_HDA1_TX_MSGS);
    } else {
      ret = hyundai_canfd_alt_buttons ? BUILD_SAFETY_CFG(hyundai_canfd_alt_buttons_rx_checks[gas], HYUNDAI_CANFD_HDA1_TX_MSGS) : \
                                        BUILD_SAFETY_CFG(hyundai_canfd_rx_checks[gas], HYUNDAI_CANFD_HDA1_TX_MSGS);
      if (hyundai_canfd_lfa_alt_steering) {
        SET_TX_MSGS(HYUNDAI_CANFD_HDA1_CCNC_LFA_ALT_TX_MSGS, ret);
      } else if (hyundai_canfd_ccnc) {
        SET_TX_MSGS(HYUNDAI_CANFD_HDA1_CCNC_TX_MSGS, ret);
      } else {
      }
    }
  }

  // FrogPilot variables
  hyundai_canfd_taco_torque_hack = GET_FLAG(param, HYUNDAI_PARAM_CANFD_TACO_TORQUE_HACK);

  return ret;
}

const safety_hooks hyundai_canfd_hooks = {
  .init = hyundai_canfd_init,
  .rx = hyundai_canfd_rx_hook,
  .tx = hyundai_canfd_tx_hook,
  .fwd = hyundai_canfd_fwd_hook,
  .get_counter = hyundai_canfd_get_counter,
  .get_checksum = hyundai_canfd_get_checksum,
  .compute_checksum = hyundai_common_canfd_compute_checksum,
};
