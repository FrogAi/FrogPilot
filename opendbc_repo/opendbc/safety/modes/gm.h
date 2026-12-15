#ifndef SAFETY_MODES_GM_H
#define SAFETY_MODES_GM_H

#include "opendbc/safety/declarations.h"
#include "opendbc/safety/modes/body.h"

// TODO: do checksum and counter checks. Add correct timestep, 0.1s for now.
#define GM_COMMON_RX_CHECKS \
    {.msg = {{0x184, 0, 8, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \
    {.msg = {{0x34A, 0, 5, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \
    {.msg = {{0x1E1, 0, 7, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \
    {.msg = {{0xBE, 0, 6, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true},    /* Volt, Silverado, Acadia Denali */ \
             {0xBE, 0, 7, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true},    /* Bolt EUV */ \
             {0xBE, 0, 8, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}}},  /* Escalade */ \
    {.msg = {{0x1C4, 0, 8, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \
    {.msg = {{0xC9, 0, 8, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \

// OPGM variables
#define OPGM_GM_COMMON_RX_CHECKS \
    {.msg = {{0x184, 0, 8, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \
    {.msg = {{0x34A, 0, 5, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \
    {.msg = {{0x1E1, 0, 7, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \
    {.msg = {{0x1C4, 0, 8, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \
    {.msg = {{0xC9, 0, 8, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \

#define GM_BTN_RESUME 2U
#define GM_BTN_SET 3U
#define GM_BTN_CANCEL 6U

// OPGM variables
static uint8_t gm_interceptor_get_counter(const CANPacket_t *msg) {
  return msg->data[4] & 0xFU;
}

static uint32_t gm_interceptor_get_checksum(const CANPacket_t *msg) {
  return msg->data[5];
}

static void gm_rx_hook(const CANPacket_t *msg) {
  const uint32_t GM_STANDSTILL_THRSLD = 10U;  // 0.311kph

  if (msg_matches(msg, 0x184U, 0U)) {
    int torque_driver_new = to_signed(GET_BYTES_BE(msg, 6, 2) & 0x7FFU, 11);
    // update array of samples
    update_sample(&safety.torque_driver, torque_driver_new);
  }

  // sample rear wheel speeds
  if (msg_matches(msg, 0x34AU, 0U)) {
    uint32_t left_rear_speed = GET_BYTES_BE(msg, 0, 2);
    uint32_t right_rear_speed = GET_BYTES_BE(msg, 2, 2);
    safety.vehicle_moving = (left_rear_speed > GM_STANDSTILL_THRSLD) || (right_rear_speed > GM_STANDSTILL_THRSLD);
  }

  // ACC steering wheel buttons (GM_CAM is tied to the PCM)
  if (msg_matches(msg, 0x1E1U, 0U) && !safety_setup.gm_pcm_cruise && (safety_setup.gm_gas_interceptor || !safety_setup.gm_no_acc)) {
    uint8_t button = (msg->data[5] & 0x70U) >> 4;

    // enter controls on falling edge of set or rising edge of resume (avoids fault)
    bool set = (button != GM_BTN_SET) && (safety.cruise_button_prev == GM_BTN_SET);
    bool res = (button == GM_BTN_RESUME) && (safety.cruise_button_prev != GM_BTN_RESUME);
    if (set || res) {
      enter_controls();
    }

    // exit controls on cancel press
    if (button == GM_BTN_CANCEL) {
      exit_controls();
    }

    safety.cruise_button_prev = button;
  }

  // Reference for brake pressed signals:
  // https://github.com/commaai/openpilot/blob/master/selfdrive/car/gm/carstate.py
  if (msg_matches(msg, 0xBEU, 0U) && (safety_setup.gm_hw == GM_ASCM)) {
    safety.brake_pressed = msg->data[1] >= 8U;
  }

  if (msg_matches(msg, 0xC9U, 0U) && (safety_setup.gm_hw == GM_CAM) && !safety_setup.gm_ebcm_brake) {
    safety.brake_pressed = GET_BIT(msg, 40U);
  }

  if (msg_matches(msg, 0x1C4U, 0U)) {
    if (!safety_setup.gm_gas_interceptor) {
      safety.gas_pressed = msg->data[5] != 0U;
    }

    // enter controls on rising edge of ACC, exit controls when ACC off
    if ((safety_setup.gm_pcm_cruise && !safety_setup.gm_no_acc) || safety_setup.gm_no_acc_pcm_cruise) {
      bool cruise_engaged = (msg->data[1] >> 5) != 0U;
      pcm_cruise_check(cruise_engaged);
    }
  }

  if (msg_matches(msg, 0xBDU, 0U)) {
    safety.regen_braking = (msg->data[0] >> 4) != 0U;
  }

  // OPGM variables
  const uint32_t GM_INTERCEPTOR_THRESHOLD = 550U;  // a Bolt's pedal reads 442 to 460 with no foot on it

  if (msg_matches(msg, 0x201U, 0U)) {
    safety.gas_pressed = ((GET_BYTES_BE(msg, 0, 2) + GET_BYTES_BE(msg, 2, 2)) / 2U) > GM_INTERCEPTOR_THRESHOLD;
  }

  if (msg_matches(msg, 0xC9U, 0U) && safety_setup.gm_no_acc && !safety_setup.gm_no_acc_pcm_cruise) {
    bool cruise_engaged = (msg->data[3] >> 6) != 0U;

    // openpilot doesn't use the car's own cruise with a pedal, so cruise never turns controls on or off
    if (safety_setup.gm_gas_interceptor) {
      safety.cruise_engaged_prev = cruise_engaged;
    } else {
      pcm_cruise_check(cruise_engaged);
    }
  }

  // A loose push rod can turn the ECM's brake flag on by itself, so the Volts with a pedal or the harness at the ASCM, the only modes that list
  // 0xF1, read the brake module's pedal position, at 8 as stock reads the ECM's
  if (msg_matches(msg, 0xF1U, 0U)) {
    safety.brake_pressed = msg->data[1] >= 8U;
  }
}

static bool gm_tx_hook(const CANPacket_t *msg) {
  const TorqueSteeringLimits GM_STEERING_LIMITS = {
    .max_torque = 300,
    .max_rate_up = 10,
    .max_rate_down = 15,
    .driver_torque_allowance = 65,
    .driver_torque_multiplier = 4,
    .max_rt_delta = 128,
    .type = TorqueDriverLimited,
  };

  bool tx = true;

  // BRAKE: safety check
  if (msg->addr == 0x315U) {
    uint32_t brake = GET_BYTES_BE(msg, 0, 2) & 0xFFFU;
    brake = (0x1000U - brake) & 0xFFFU;
    if (longitudinal_brake_checks((int)brake, *safety_setup.gm_long_limits)) {
      tx = false;
    }
  }

  // LKA STEER: safety check
  if (msg->addr == 0x180U) {
    int desired_torque = to_signed(GET_BYTES_BE(msg, 0, 2) & 0x7FFU, 11);

    bool steer_req = GET_BIT(msg, 3U);

    if (steer_torque_cmd_checks(desired_torque, steer_req, GM_STEERING_LIMITS)) {
      tx = false;
    }
  }

  // GAS/REGEN: safety check
  if (msg->addr == 0x2CBU) {
    bool apply = GET_BIT(msg, 0U);
    // convert float CAN signal to an int for gas checks: 22534 / 0.125 = 180272
    int gas_regen = from_offset(GET_BYTES_BE(msg, 1, 3) & 0x7FFFFU, 180272);

    // Allow apply bit in pre-enabled and overriding states
    const bool apply_violation = !safety.controls_allowed && apply;
    const bool gas_violation = longitudinal_gas_checks(gas_regen, *safety_setup.gm_long_limits);
    bool violation = apply_violation || gas_violation;

    if (violation) {
      tx = false;
    }
  }

  // BUTTONS: used for resume spamming and cruise cancellation with stock longitudinal
  if (safety_setup.gm_pcm_cruise && (msg->addr == 0x1E1U)) {
    uint8_t button = (msg->data[5] >> 4) & 0x7U;

    bool allowed_cancel = (button == 6U) && safety.cruise_engaged_prev;
    if (!allowed_cancel) {
      tx = false;
    }
  }

  // OPGM variables
  if ((msg->addr == 0x1E1U) && !safety_setup.gm_pcm_cruise) {
    uint8_t button = (msg->data[5] >> 4) & 0x7U;

    bool cc_long_button = !safety_setup.gm_gas_interceptor && ((button == GM_BTN_RESUME) || (button == GM_BTN_SET));
    bool allowed_button = (button == GM_BTN_CANCEL) || (cc_long_button && get_longitudinal_allowed());

    if (!allowed_button || !safety.cruise_engaged_prev) {
      tx = false;
    }
  }

  if (msg->addr == 0x200U) {
    uint32_t max_gas_command;
    uint32_t max_gas_command2;

    if (safety_setup.gm_no_acc) {
      // 66% of the pedal in each of the two commands, just over the 65% openpilot asks for at most
      max_gas_command = 1943U;
      max_gas_command2 = 972U;
    } else if (safety_setup.gm_hw_ascm_long) {
      // 7% of the Volt's pedal, by OPGM's unmeasured scale in gm_global_a_powertrain_volt.py
      max_gas_command = 411U;
      max_gas_command2 = 804U;
    } else {
      // 7% of the pedal, OPGM's tap to have the car's own cruise let go of a stop
      max_gas_command = 747U;
      max_gas_command2 = 375U;
    }

    bool gas_allowed = get_longitudinal_allowed() && !safety.brake_pressed_prev && !safety.regen_braking_prev;
    bool gas_too_high = (GET_BYTES_BE(msg, 0, 2) > max_gas_command) || (GET_BYTES_BE(msg, 2, 2) > max_gas_command2);

    if (gas_too_high || (!gas_allowed && (GET_BYTES_LE(msg, 0, 4) != 0U))) {
      tx = false;
    }
  }

  return tx;
}

static safety_config gm_init(uint16_t param) {
  const uint16_t GM_PARAM_HW_CAM = 1;
  const uint16_t GM_PARAM_EV = 4;
  const uint16_t GM_PARAM_NO_ACCELERATOR_POS = 256;

  // common safety checks assume unscaled integer values
  enum { GM_GAS_TO_CAN = 8 };  // 1 / 0.125

  static const LongitudinalLimits GM_ASCM_LONG_LIMITS = {
    .max_gas = 1018 * GM_GAS_TO_CAN,
    .min_gas = -650 * GM_GAS_TO_CAN,
    .inactive_gas = -650 * GM_GAS_TO_CAN,
    .max_brake = 400,
  };

  static const CanMsg GM_ASCM_TX_MSGS[] = {
    {0x180, 0, 4, .check_relay = true},
    {0x409, 0, 7, .check_relay = false},
    {0x40A, 0, 7, .check_relay = false},
    {0x2CB, 0, 8, .check_relay = true},
    {0x370, 0, 6, .check_relay = false},
    {0xA1, 1, 7, .check_relay = false},
    {0x306, 1, 8, .check_relay = false},
    {0x308, 1, 7, .check_relay = false},
    {0x310, 1, 2, .check_relay = false},
    {0x315, 2, 5, .check_relay = false},
  };

  static const LongitudinalLimits GM_CAM_LONG_LIMITS = {
    .max_gas = 1346 * GM_GAS_TO_CAN,
    .min_gas = -540 * GM_GAS_TO_CAN,
    .inactive_gas = -500 * GM_GAS_TO_CAN,
    .max_brake = 400,
  };

#ifdef ALLOW_DEBUG
  // block PSCMStatus (0x184); forwarded through openpilot to hide an alert from the camera
  static const CanMsg GM_CAM_LONG_TX_MSGS[] = {
    {0x180, 0, 4, .check_relay = true},
    {0x315, 0, 5, .check_relay = true},
    {0x2CB, 0, 8, .check_relay = true},
    {0x370, 0, 6, .check_relay = true},
    {0x184, 2, 8, .check_relay = true},
  };
#endif

  static const RxCheck gm_rx_checks[] = {
    GM_COMMON_RX_CHECKS
  };

  static const RxCheck gm_ev_rx_checks[] = {
    GM_COMMON_RX_CHECKS
    {.msg = {{0xBD, 0, 7, 40U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},
  };

  static const CanMsg GM_CAM_TX_MSGS[] = {
    {0x180, 0, 4, .check_relay = true},
    {0x1E1, 2, 7, .check_relay = false},
    {0x184, 2, 8, .check_relay = true},
  };

  if (GET_FLAG(param, GM_PARAM_HW_CAM)) {
    safety_setup.gm_hw = GM_CAM;
    safety_setup.gm_long_limits = &GM_CAM_LONG_LIMITS;
  } else {
    safety_setup.gm_hw = GM_ASCM;
    safety_setup.gm_long_limits = &GM_ASCM_LONG_LIMITS;
  }

  safety_setup.gm_pcm_cruise = (safety_setup.gm_hw == GM_CAM);

  safety_config ret;
  if (safety_setup.gm_hw == GM_CAM) {
    ret = BUILD_SAFETY_CFG(gm_rx_checks, GM_CAM_TX_MSGS);
#ifdef ALLOW_DEBUG
    const uint16_t GM_PARAM_HW_CAM_LONG = 2;
    const bool gm_cam_long = GET_FLAG(param, GM_PARAM_HW_CAM_LONG);
    safety_setup.gm_pcm_cruise = !gm_cam_long;
    if (gm_cam_long) {
      ret = BUILD_SAFETY_CFG(gm_rx_checks, GM_CAM_LONG_TX_MSGS);
    }
#endif
  } else {
    ret = BUILD_SAFETY_CFG(gm_rx_checks, GM_ASCM_TX_MSGS);
  }

  const bool gm_ev = GET_FLAG(param, GM_PARAM_EV);
  if (gm_ev) {
    SET_RX_CHECKS(gm_ev_rx_checks, ret);
  }

  // ASCM does not forward any messages
  if (safety_setup.gm_hw == GM_ASCM) {
    ret.disable_forwarding = true;
  }

  // OPGM variables
  const uint16_t GM_PARAM_GAS_INTERCEPTOR = 8;
  const uint16_t GM_PARAM_HW_ASCM_LONG = 16;
  const uint16_t GM_PARAM_NO_ACC = 32;
  const uint16_t GM_PARAM_NO_ACC_PCM_CRUISE = 64;

  // block PSCMStatus (0x184); forwarded through openpilot to hide an alert from the camera
  static const CanMsg GM_CAM_LONG_INTERCEPTOR_TX_MSGS[] = {
    {0x180, 0, 4, .check_relay = true},
    {0x315, 0, 5, .check_relay = true},
    {0x2CB, 0, 8, .check_relay = true},
    {0x370, 0, 6, .check_relay = true},
    {0x200, 0, 6, .check_relay = false},
    {0x184, 2, 8, .check_relay = true},
  };

  static const CanMsg GM_NO_ACC_INTERCEPTOR_TX_MSGS[] = {
    {0x180, 0, 4, .check_relay = true},
    {0x1E1, 0, 7, .check_relay = false},
    {0x200, 0, 6, .check_relay = false},
    {0x184, 2, 8, .check_relay = true},
  };

  // Cars without ACC cancel the car's cruise on the powertrain bus
  static const CanMsg GM_NO_ACC_TX_MSGS[] = {
    {0x180, 0, 4, .check_relay = true},
    {0x1E1, 0, 7, .check_relay = false},
    {0x184, 2, 8, .check_relay = true},
  };

  static const RxCheck gm_cam_long_interceptor_ev_rx_checks[] = {
    GM_COMMON_RX_CHECKS
    {.msg = {{0xBD, 0, 7, 40U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},
    {.msg = {{0x201, 0, 6, 50U, .max_counter = 15U, .ignore_quality_flag = true}, { 0 }, { 0 }}},
  };

  static const RxCheck gm_cam_long_interceptor_rx_checks[] = {
    GM_COMMON_RX_CHECKS
    {.msg = {{0x201, 0, 6, 50U, .max_counter = 15U, .ignore_quality_flag = true}, { 0 }, { 0 }}},
  };

  static const RxCheck gm_hw_ascm_long_rx_checks[] = {
    GM_COMMON_RX_CHECKS
    {.msg = {{0xBD, 0, 7, 40U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},
    {.msg = {{0xF1, 0, 6, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},
    {.msg = {{0x201, 0, 6, 50U, .max_counter = 15U, .ignore_quality_flag = true}, { 0 }, { 0 }}},
  };

  static const RxCheck gm_no_acc_ev_rx_checks[] = {
    OPGM_GM_COMMON_RX_CHECKS
    {.msg = {{0xBD, 0, 7, 40U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},
  };

  static const RxCheck gm_no_acc_interceptor_ev_rx_checks[] = {
    OPGM_GM_COMMON_RX_CHECKS
    {.msg = {{0xBD, 0, 7, 40U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},
    {.msg = {{0x201, 0, 6, 50U, .max_counter = 15U, .ignore_quality_flag = true}, { 0 }, { 0 }}},
  };

  static const RxCheck gm_no_acc_rx_checks[] = {
    OPGM_GM_COMMON_RX_CHECKS
  };

  static const RxCheck gm_no_accelerator_pos_ev_rx_checks[] = {
    OPGM_GM_COMMON_RX_CHECKS
    {.msg = {{0xBD, 0, 7, 40U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},
    {.msg = {{0xF1, 0, 6, 10U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},
  };

  static const RxCheck gm_no_accelerator_pos_rx_checks[] = {
    OPGM_GM_COMMON_RX_CHECKS
  };

  safety_setup.gm_no_acc = GET_FLAG(param, GM_PARAM_NO_ACC) && (safety_setup.gm_hw == GM_CAM);
  safety_setup.gm_no_acc_pcm_cruise = GET_FLAG(param, GM_PARAM_NO_ACC_PCM_CRUISE) && safety_setup.gm_no_acc;

  // The pedal drives electric cars without ACC. On cars with ACC, openpilot has to be sending their ACC commands, and it only taps the pedal
  const bool gm_acc_long = (safety_setup.gm_hw == GM_CAM) && !safety_setup.gm_no_acc && !safety_setup.gm_pcm_cruise;
  safety_setup.gm_gas_interceptor = GET_FLAG(param, GM_PARAM_GAS_INTERCEPTOR) && (gm_acc_long || (gm_ev && safety_setup.gm_no_acc));

  // The Volt with a pedal, whose ACC commands openpilot sends through the camera harness under the ASCM Volt's limits
  safety_setup.gm_hw_ascm_long = GET_FLAG(param, GM_PARAM_HW_ASCM_LONG) && gm_acc_long && gm_ev && safety_setup.gm_gas_interceptor;

  // Cars with ACC that don't send ECMAcceleratorPos (0xBE)
  const bool gm_no_accelerator_pos = GET_FLAG(param, GM_PARAM_NO_ACCELERATOR_POS) && !safety_setup.gm_gas_interceptor &&
                                     (safety_setup.gm_hw == GM_CAM) && !safety_setup.gm_no_acc;

  safety_setup.gm_ebcm_brake = (gm_ev && gm_no_accelerator_pos) || safety_setup.gm_hw_ascm_long;

  if (safety_setup.gm_gas_interceptor && safety_setup.gm_no_acc) {
    safety_setup.gm_pcm_cruise = false;

    ret = BUILD_SAFETY_CFG(gm_no_acc_interceptor_ev_rx_checks, GM_NO_ACC_INTERCEPTOR_TX_MSGS);
  } else if (gm_ev && safety_setup.gm_no_acc) {
    ret = BUILD_SAFETY_CFG(gm_no_acc_ev_rx_checks, GM_NO_ACC_TX_MSGS);
  } else if (safety_setup.gm_no_acc) {
    ret = BUILD_SAFETY_CFG(gm_no_acc_rx_checks, GM_NO_ACC_TX_MSGS);
  } else if (safety_setup.gm_hw_ascm_long) {
    safety_setup.gm_long_limits = &GM_ASCM_LONG_LIMITS;

    ret = BUILD_SAFETY_CFG(gm_hw_ascm_long_rx_checks, GM_CAM_LONG_INTERCEPTOR_TX_MSGS);
  } else if (gm_ev && safety_setup.gm_gas_interceptor) {
    ret = BUILD_SAFETY_CFG(gm_cam_long_interceptor_ev_rx_checks, GM_CAM_LONG_INTERCEPTOR_TX_MSGS);
  } else if (safety_setup.gm_gas_interceptor) {
    ret = BUILD_SAFETY_CFG(gm_cam_long_interceptor_rx_checks, GM_CAM_LONG_INTERCEPTOR_TX_MSGS);
  } else if (gm_ev && gm_no_accelerator_pos) {
    SET_RX_CHECKS(gm_no_accelerator_pos_ev_rx_checks, ret);
  } else if (gm_no_accelerator_pos) {
    SET_RX_CHECKS(gm_no_accelerator_pos_rx_checks, ret);
  } else {
    // Keep stock's lists from above
  }

  return ret;
}

static const safety_hooks gm_hooks = {
  .init = gm_init,
  .rx = gm_rx_hook,
  .tx = gm_tx_hook,

  // OPGM variables
  .compute_checksum = body_compute_checksum,
  .get_checksum = gm_interceptor_get_checksum,
  .get_counter = gm_interceptor_get_counter,
};

#endif  // SAFETY_MODES_GM_H
