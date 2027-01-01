#ifndef SAFETY_MODES_GAS_INTERCEPTOR_COMMON_H
#define SAFETY_MODES_GAS_INTERCEPTOR_COMMON_H

#include "opendbc/safety/declarations.h"
#include "opendbc/safety/modes/body.h"

#define GAS_INTERCEPTOR_RX_CHECK \
    {.msg = {{0x201, 0, 6, 50U, .max_counter = 15U, .ignore_quality_flag = true}, { 0 }, { 0 }}}, \

static bool gas_interceptor_checks(const CANPacket_t *msg) {
  const bool gas_allowed = get_longitudinal_allowed() && !safety.brake_pressed_prev;
  return !gas_allowed && (GET_BYTES_LE(msg, 0, 4) != 0U);
}

static uint8_t gas_interceptor_get_counter(const CANPacket_t *msg) {
  return msg->data[4] & 0xFU;
}

static uint32_t gas_interceptor_get_checksum(const CANPacket_t *msg) {
  return msg->data[5];
}

static uint32_t gas_interceptor_get_gas(const CANPacket_t *msg) {
  return (GET_BYTES_BE(msg, 0, 2) + GET_BYTES_BE(msg, 2, 2)) / 2U;
}

#endif  // SAFETY_MODES_GAS_INTERCEPTOR_COMMON_H
