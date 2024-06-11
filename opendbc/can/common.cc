#include "opendbc/can/common.h"

#include <array>

void pedal_setup_signal(Signal &sig, const std::string& dbc_name, int line_num) {
  if (sig.name == "CHECKSUM_PEDAL") {
    DBC_ASSERT(sig.size == 8, "INTERCEPTOR CHECKSUM is not 8 bits long");
    sig.type = PEDAL_CHECKSUM;

    // OPGM variables
    sig.calc_checksum = &pedal_checksum;
  } else if (sig.name == "COUNTER_PEDAL") {
    DBC_ASSERT(sig.size == 4, "INTERCEPTOR COUNTER is not 4 bits long");
    sig.type = COUNTER;
  }
}

void hyundai_can_canfd_blended_setup_signal(Signal &sig, const std::string& dbc_name, int line_num) {
  if (sig.name == "_CHECKSUM" || sig.name == "CF_Lkas_Chksum" || sig.name == "CR_FCA_ChkSum" || sig.name == "CR_VSM_ChkSum") {
    sig.type = HYUNDAI_CHECKSUM;
    sig.calc_checksum = &hyundai_can_canfd_blended_checksum;
  }
}

void rivian_setup_signal(Signal &sig, const std::string& dbc_name, int line_num) {
  // OCS_Checksum is the only one in the other byte order, and nothing reads its message
  if (endswith(sig.name, "_Checksum") && !sig.is_little_endian) {
    sig.type = RIVIAN_CHECKSUM;
    sig.calc_checksum = &rivian_checksum;
  }
}

void tesla_hw1_setup_signal(Signal &sig, const std::string& dbc_name, int line_num) {
  // the messages whose checksum and counter the port's author calls verified on his own drives
  // he says every frame matched only for ESP_B and MCU_chassisControl
  for (const char *msg_name : {"DAS_control", "DAS_steeringControl", "DI_state", "DI_torque1", "DI_torque2",
                               "EPAS_sysStatus", "ESP_B", "GTW_status", "MCU_chassisControl"}) {
    if (sig.name == std::string(msg_name) + "Counter") {
      sig.type = COUNTER;
    } else if (sig.name == std::string(msg_name) + "Checksum") {
      sig.type = TESLA_CHECKSUM;
      sig.calc_checksum = &tesla_hw1_checksum;
    }
  }
}

void tesla_setup_signal(Signal &sig, const std::string& dbc_name, int line_num) {
  if (endswith(sig.name, "Counter")) {
    sig.type = COUNTER;
  } else if (endswith(sig.name, "Checksum")) {
    sig.type = TESLA_CHECKSUM;
    sig.calc_checksum = &tesla_checksum;
  }
}

unsigned int honda_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  int s = 0;
  bool extended = address > 0x7FF;
  while (address) { s += (address & 0xF); address >>= 4; }
  for (int i = 0; i < d.size(); i++) {
    uint8_t x = d[i];
    if (i == d.size()-1) x >>= 4; // remove checksum
    s += (x & 0xF) + (x >> 4);
  }
  s = 8-s;
  if (extended) s += 3;  // extended can

  return s & 0xF;
}

unsigned int toyota_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  unsigned int s = d.size();
  while (address) { s += address & 0xFF; address >>= 8; }
  for (int i = 0; i < d.size() - 1; i++) { s += d[i]; }

  return s & 0xFF;
}

unsigned int subaru_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  unsigned int s = 0;
  while (address) { s += address & 0xFF; address >>= 8; }

  // skip checksum in first byte
  for (int i = 1; i < d.size(); i++) { s += d[i]; }

  return s & 0xFF;
}

unsigned int chrysler_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  // jeep chrysler canbus checksum from http://illmatics.com/Remote%20Car%20Hacking.pdf
  uint8_t checksum = 0xFF;
  for (int j = 0; j < (d.size() - 1); j++) {
    uint8_t shift = 0x80;
    uint8_t curr = d[j];
    for (int i = 0; i < 8; i++) {
      uint8_t bit_sum = curr & shift;
      uint8_t temp_chk = checksum & 0x80U;
      if (bit_sum != 0U) {
        bit_sum = 0x1C;
        if (temp_chk != 0U) {
          bit_sum = 1;
        }
        checksum = checksum << 1;
        temp_chk = checksum | 1U;
        bit_sum ^= temp_chk;
      } else {
        if (temp_chk != 0U) {
          bit_sum = 0x1D;
        }
        checksum = checksum << 1;
        bit_sum ^= checksum;
      }
      checksum = bit_sum;
      shift = shift >> 1;
    }
  }
  return ~checksum & 0xFF;
}

// Static lookup table for fast computation of CRCs
uint8_t crc8_lut_8h2f[256]; // CRC8 poly 0x2F, aka 8H2F/AUTOSAR
uint8_t crc8_lut_j1850[256]; // CRC8 poly 0x1D, aka SAE J1850
uint16_t crc16_lut_xmodem[256]; // CRC16 poly 0x1021, aka XMODEM

void gen_crc_lookup_table_8(uint8_t poly, uint8_t crc_lut[]) {
  uint8_t crc;
  int i, j;

   for (i = 0; i < 256; i++) {
    crc = i;
    for (j = 0; j < 8; j++) {
      if ((crc & 0x80) != 0)
        crc = (uint8_t)((crc << 1) ^ poly);
      else
        crc <<= 1;
    }
    crc_lut[i] = crc;
  }
}

void gen_crc_lookup_table_16(uint16_t poly, uint16_t crc_lut[]) {
  uint16_t crc;
  int i, j;

   for (i = 0; i < 256; i++) {
    crc = i << 8;
    for (j = 0; j < 8; j++) {
      if ((crc & 0x8000) != 0) {
        crc = (uint16_t)((crc << 1) ^ poly);
      } else {
        crc <<= 1;
      }
    }
    crc_lut[i] = crc;
  }
}

// Initializes CRC lookup tables at module initialization
struct CrcInitializer {
  CrcInitializer() {
    gen_crc_lookup_table_8(0x1D, crc8_lut_j1850);    // CRC-8 SAE J1850 for Hyundai and Rivian
    gen_crc_lookup_table_8(0x2F, crc8_lut_8h2f);    // CRC-8 8H2F/AUTOSAR for Volkswagen
    gen_crc_lookup_table_16(0x1021, crc16_lut_xmodem);    // CRC-16 XMODEM for HKG CAN FD
  }
};

static CrcInitializer crcInitializer;

unsigned int volkswagen_mqb_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  // Volkswagen uses standard CRC8 8H2F/AUTOSAR, but they compute it with
  // a magic variable padding byte tacked onto the end of the payload.
  // https://www.autosar.org/fileadmin/user_upload/standards/classic/4-3/AUTOSAR_SWS_CRCLibrary.pdf

  uint8_t crc = 0xFF; // Standard init value for CRC8 8H2F/AUTOSAR

  // CRC the payload first, skipping over the first byte where the CRC lives.
  for (int i = 1; i < d.size(); i++) {
    crc ^= d[i];
    crc = crc8_lut_8h2f[crc];
  }

  // Look up and apply the magic final CRC padding byte, which permutes by CAN
  // address, and additionally (for SOME addresses) by the message counter.
  uint8_t counter = d[1] & 0x0F;
  switch (address) {
    case 0x86:  // LWI_01 Steering Angle
      crc ^= (uint8_t[]){0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86, 0x86}[counter];
      break;
    case 0x9F:  // LH_EPS_03 Electric Power Steering
      crc ^= (uint8_t[]){0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5, 0xF5}[counter];
      break;
    case 0xAD:  // Getriebe_11 Automatic Gearbox
      crc ^= (uint8_t[]){0x3F, 0x69, 0x39, 0xDC, 0x94, 0xF9, 0x14, 0x64, 0xD8, 0x6A, 0x34, 0xCE, 0xA2, 0x55, 0xB5, 0x2C}[counter];
      break;
    case 0xDB:  // AWV_03 Front Assist
      crc ^= (uint8_t[]){0x09, 0xFA, 0xCA, 0x8E, 0x62, 0xD5, 0xD1, 0xF0, 0x31, 0xA0, 0xAF, 0xDA, 0x4D, 0x1A, 0x0A, 0x97}[counter];
      break;
    case 0xFC:  // ESC_51 Wheel speeds
      crc ^= (uint8_t[]){0x77, 0x5C, 0xA0, 0x89, 0x4B, 0x7C, 0xBB, 0xD6, 0x1F, 0x6C, 0x4F, 0xF6, 0x20, 0x2B, 0x43, 0xDD}[counter];
      break;
    case 0xFD:  // ESP_21 Electronic Stability Program
      crc ^= (uint8_t[]){0xB4, 0xEF, 0xF8, 0x49, 0x1E, 0xE5, 0xC2, 0xC0, 0x97, 0x19, 0x3C, 0xC9, 0xF1, 0x98, 0xD6, 0x61}[counter];
      break;
    case 0x102: // ESC_50 Yaw rate and lateral acceleration
      crc ^= (uint8_t[]){0xD7, 0x12, 0x85, 0x7E, 0x0B, 0x34, 0xFA, 0x16, 0x7A, 0x25, 0x2D, 0x8F, 0x04, 0x8E, 0x5D, 0x35}[counter];
      break;
    case 0x106: // ESP_05 Electronic Stability Program
      crc ^= (uint8_t[]){0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07, 0x07}[counter];
      break;
    case 0x10B: // Motor_51 Accelerator and cruise state
      crc ^= (uint8_t[]){0x77, 0x5C, 0xA0, 0x89, 0x4B, 0x7C, 0xBB, 0xD6, 0x1F, 0x6C, 0x4F, 0xF6, 0x20, 0x2B, 0x43, 0xDD}[counter];
      break;
    case 0x117: // ACC_10 Automatic Cruise Control
      crc ^= (uint8_t[]){0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16, 0x16}[counter];
      break;
    case 0x120: // TSK_06 Drivetrain Coordinator
      crc ^= (uint8_t[]){0xC4, 0xE2, 0x4F, 0xE4, 0xF8, 0x2F, 0x56, 0x81, 0x9F, 0xE5, 0x83, 0x44, 0x05, 0x3F, 0x97, 0xDF}[counter];
      break;
    case 0x121: // Motor_20 Driver Throttle Inputs
      crc ^= (uint8_t[]){0xE9, 0x65, 0xAE, 0x6B, 0x7B, 0x35, 0xE5, 0x5F, 0x4E, 0xC7, 0x86, 0xA2, 0xBB, 0xDD, 0xEB, 0xB4}[counter];
      break;
    case 0x122: // ACC_06 Automatic Cruise Control
      crc ^= (uint8_t[]){0x37, 0x7D, 0xF3, 0xA9, 0x18, 0x46, 0x6D, 0x4D, 0x3D, 0x71, 0x92, 0x9C, 0xE5, 0x32, 0x10, 0xB9}[counter];
      break;
    case 0x126: // HCA_01 Heading Control Assist
      crc ^= (uint8_t[]){0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA, 0xDA}[counter];
      break;
    case 0x12B: // GRA_ACC_01 Steering wheel controls for ACC
      crc ^= (uint8_t[]){0x6A, 0x38, 0xB4, 0x27, 0x22, 0xEF, 0xE1, 0xBB, 0xF8, 0x80, 0x84, 0x49, 0xC7, 0x9E, 0x1E, 0x2B}[counter];
      break;
    case 0x12E: // ACC_07 Automatic Cruise Control
      crc ^= (uint8_t[]){0xF8, 0xE5, 0x97, 0xC9, 0xD6, 0x07, 0x47, 0x21, 0x66, 0xDD, 0xCF, 0x6F, 0xA1, 0x94, 0x74, 0x63}[counter];
      break;
    case 0x139: // VMM_02 Brake status
      crc ^= (uint8_t[]){0xED, 0x03, 0x1C, 0x13, 0xC6, 0x23, 0x78, 0x7A, 0x8B, 0x40, 0x14, 0x51, 0xBF, 0x68, 0x32, 0xBA}[counter];
      break;
    case 0x13D: // QFK_01 Steering curvature
      crc ^= (uint8_t[]){0x20, 0xCA, 0x68, 0xD5, 0x1B, 0x31, 0xE2, 0xDA, 0x08, 0x0A, 0xD4, 0xDE, 0x9C, 0xE4, 0x35, 0x5B}[counter];
      break;
    case 0x14C: // Motor_54 Accelerator position
      crc ^= (uint8_t[]){0x16, 0x35, 0x59, 0x15, 0x9A, 0x2A, 0x97, 0xB8, 0x0E, 0x4E, 0x30, 0xCC, 0xB3, 0x07, 0x01, 0xAD}[counter];
      break;
    case 0x14D: // ACC_18 Automatic Cruise Control
      crc ^= (uint8_t[]){0x1A, 0x65, 0x81, 0x96, 0xC0, 0xDF, 0x11, 0x92, 0xD3, 0x61, 0xC6, 0x95, 0x8C, 0x29, 0x21, 0xB5}[counter];
      break;
    case 0x187: // Motor_EV_01 gearshift position for BEVs with no transmission
      crc ^= (uint8_t[]){0x7F, 0xED, 0x17, 0xC2, 0x7C, 0xEB, 0x44, 0x21, 0x01, 0xFA, 0xDB, 0x15, 0x4A, 0x6B, 0x23, 0x05}[counter];
      break;
    case 0x1A4: // EA_01 Emergency Assist
      crc ^= (uint8_t[]){0x69, 0xBB, 0x54, 0xE6, 0x4E, 0x46, 0x8D, 0x7B, 0xEA, 0x87, 0xE9, 0xB3, 0x63, 0xCE, 0xF8, 0xBF}[counter];
      break;
    case 0x1F0: // EA_02 Emergency Assist
      crc ^= (uint8_t[]){0x2F, 0x3C, 0x22, 0x60, 0x18, 0xEB, 0x63, 0x76, 0xC5, 0x91, 0x0F, 0x27, 0x34, 0x04, 0x7F, 0x02}[counter];
      break;
    case 0x20A: // EML_06 Drivetrain
      crc ^= (uint8_t[]){0x9D, 0xE8, 0x36, 0xA1, 0xCA, 0x3B, 0x1D, 0x33, 0xE0, 0xD5, 0xBB, 0x5F, 0xAE, 0x3C, 0x31, 0x9F}[counter];
      break;
    case 0x25D: // KLR_01 Capacitive steering wheel
      crc ^= (uint8_t[]){0xDA, 0x6B, 0x0E, 0xB2, 0x78, 0xBD, 0x5A, 0x81, 0x7B, 0xD6, 0x41, 0x39, 0x76, 0xB6, 0xD7, 0x35}[counter];
      break;
    case 0x26B: // TA_01 Travel Assist
      crc ^= (uint8_t[]){0xCE, 0xCC, 0xBD, 0x69, 0xA1, 0x3C, 0x18, 0x76, 0x0F, 0x04, 0xF2, 0x3A, 0x93, 0x24, 0x19, 0x51}[counter];
      break;
    case 0x30C: // ACC_02 Automatic Cruise Control
      crc ^= (uint8_t[]){0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F, 0x0F}[counter];
      break;
    case 0x30F: // SWA_01 Lane Change Assist (SpurWechselAssistent)
      crc ^= (uint8_t[]){0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C, 0x0C}[counter];
      break;
    case 0x324: // ACC_04 Automatic Cruise Control
      crc ^= (uint8_t[]){0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27, 0x27}[counter];
      break;
    case 0x3BE: // Motor_14 Brake pedal switch
      crc ^= (uint8_t[]){0x1F, 0x28, 0xC6, 0x85, 0xE6, 0xF8, 0xB0, 0x19, 0x5B, 0x64, 0x35, 0x21, 0xE4, 0xF7, 0x9C, 0x24}[counter];
      break;
    case 0x3C0: // Klemmen_Status_01 ignition and starting status
      crc ^= (uint8_t[]){0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3, 0xC3}[counter];
      break;
    case 0x65D: // ESP_20 Electronic Stability Program
      crc ^= (uint8_t[]){0xAC, 0xB3, 0xAB, 0xEB, 0x7A, 0xE1, 0x3B, 0xF7, 0x73, 0xBA, 0x7C, 0x9E, 0x06, 0x5F, 0x02, 0xD9}[counter];
      break;
    default:    // As-yet undefined CAN message, CRC check expected to fail
      printf("Attempt to CRC check undefined Volkswagen message 0x%02X\n", address);
      crc ^= (uint8_t[]){0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}[counter];
      break;
  }
  crc = crc8_lut_8h2f[crc];

  return crc ^ 0xFF; // Return after standard final XOR for CRC8 8H2F/AUTOSAR
}

// Messages that newer Volkswagen MEB cars may send with a CRC over fewer bytes, with other salts: {address, {length, salts}}
static const std::unordered_map<uint32_t, std::pair<int, std::array<uint8_t, 16>>> volkswagen_meb_alt_crc_constants = {
  {0xDB, {42, {0x09, 0xFA, 0xCA, 0x8E, 0x62, 0xD5, 0xD1, 0xF0, 0x31, 0xA0, 0xAF, 0xDA, 0x4D, 0x1A, 0x0A, 0x97}}},  // AWV_03
  {0xFC, {60, {0x69, 0xDC, 0xF9, 0x64, 0x6A, 0xCE, 0x55, 0x2C, 0xC4, 0x38, 0x8F, 0xD1, 0xC6, 0x43, 0xB4, 0xB1}}},  // ESC_51
  {0x102, {44, {0xD7, 0x12, 0x85, 0x7E, 0x0B, 0x34, 0xFA, 0x16, 0x7A, 0x25, 0x2D, 0x8F, 0x04, 0x8E, 0x5D, 0x35}}},  // ESC_50
  {0x10B, {44, {0x2C, 0xB1, 0x1A, 0x75, 0xBB, 0x65, 0x79, 0x47, 0x81, 0x2B, 0xCC, 0x96, 0x17, 0xDB, 0xC0, 0x94}}},  // Motor_51
  {0x139, {28, {0x96, 0x92, 0x95, 0xB5, 0x6E, 0xE3, 0xBD, 0xB4, 0xFA, 0xAE, 0xBE, 0xCB, 0xCF, 0xA5, 0x77, 0xEF}}},  // VMM_02
  {0x13D, {28, {0x18, 0x71, 0x10, 0x8D, 0xD7, 0xAA, 0xB0, 0x78, 0xAC, 0x12, 0xAE, 0x0C, 0xDD, 0xF1, 0x85, 0x68}}},  // QFK_01
};

unsigned int volkswagen_meb_alt_crc_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  if (volkswagen_meb_alt_crc_constants.count(address) > 0) {
    const auto &[length, salts] = volkswagen_meb_alt_crc_constants.at(address);

    uint8_t crc = 0xFF;
    for (int i = 1; i < length; i++) {
      crc ^= d[i];
      crc = crc8_lut_8h2f[crc];
    }
    crc ^= salts[d[1] & 0x0F];
    crc = crc8_lut_8h2f[crc] ^ 0xFF;

    if (crc == d[0]) {
      return crc;
    }
  }

  return volkswagen_mqb_checksum(address, sig, d);
}

unsigned int xor_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  uint8_t checksum = 0;
  int checksum_byte = sig.start_bit / 8;

  // Simple XOR over the payload, except for the byte where the checksum lives.
  for (int i = 0; i < d.size(); i++) {
    if (i != checksum_byte) {
      checksum ^= d[i];
    }
  }

  return checksum;
}

unsigned int pedal_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  uint8_t crc = 0xFF;
  uint8_t poly = 0xD5; // standard crc8

  // skip checksum byte
  for (int i = d.size()-2; i >= 0; i--) {
    crc ^= d[i];
    for (int j = 0; j < 8; j++) {
      if ((crc & 0x80) != 0) {
        crc = (uint8_t)((crc << 1) ^ poly);
      } else {
        crc <<= 1;
      }
    }
  }
  return crc;
}

unsigned int hkg_can_fd_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  uint16_t crc = 0;

  for (int i = 2; i < d.size(); i++) {
    crc = (crc << 8) ^ crc16_lut_xmodem[(crc >> 8) ^ d[i]];
  }

  // Add address to crc
  crc = (crc << 8) ^ crc16_lut_xmodem[(crc >> 8) ^ ((address >> 0) & 0xFF)];
  crc = (crc << 8) ^ crc16_lut_xmodem[(crc >> 8) ^ ((address >> 8) & 0xFF)];

  if (d.size() == 8) {
    crc ^= 0x5f29;
  } else if (d.size() == 16) {
    crc ^= 0x041d;
  } else if (d.size() == 24) {
    crc ^= 0x819d;
  } else if (d.size() == 32) {
    crc ^= 0x9f5b;
  }

  return crc;
}

unsigned int hyundai_can_canfd_blended_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  uint8_t crc = 0x22;

  for (int i = 1; i < d.size(); i++) {
    crc = crc8_lut_j1850[crc ^ d[i]];
  }

  return crc ^ 0xDF;
}

unsigned int psa_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  int checksum = 0xB;
  switch (address) {
    case 0x38D: checksum = 0x7; break;
    case 0x42D: checksum = 0xC; break;
    case 0x452: checksum = 0x4; break;
  }

  for (int i = 0; i < d.size(); i++) {
    uint8_t x = d[i];
    if (i == sig.start_bit / 8) x &= (sig.start_bit % 8 >= 4) ? 0x0F : 0xF0; // remove checksum
    checksum -= (x & 0xF) + (x >> 4);
  }

  return checksum & 0xF;
}

unsigned int rivian_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  // CRC-8 with the little-endian CAN address prepended to the payload.
  uint8_t crc = crc8_lut_j1850[address & 0xFF];
  crc = crc8_lut_j1850[crc ^ ((address >> 8) & 0xFF)];

  for (int i = 1; i < d.size(); i++) {
    crc = crc8_lut_j1850[crc ^ d[i]];
  }

  return crc;
}

unsigned int tesla_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  uint8_t checksum = (address & 0xFF) + ((address >> 8) & 0xFF);
  int checksum_byte = sig.start_bit / 8;

  for (int i = 0; i < d.size(); i++) {
    if (i != checksum_byte) {
      checksum += d[i];
    }
  }

  return checksum & 0xFF;
}

unsigned int tesla_hw1_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  if (address == 0x155) {
    // ESP_B's only covers ESP_vehicleSpeed, ESP_vehicleSpeedQF, and ESP_BCounter
    int counter = (d[7] >> 3) & 0xF;
    int speed_qf = d[7] & 0x3;
    return ~(d[5] + d[6] + (counter << 4) + (speed_qf << 2)) & 0xFF;
  }

  // Some Model S HW1 messages add a constant to the Tesla checksum
  unsigned int offset = 0;
  if (address == 0x108 || address == 0x118) {
    offset = 0xFE;  // DI_torque1, DI_torque2
  } else if (address == 0x218) {
    offset = 0x36;  // MCU_chassisControl
  } else if (address == 0x368) {
    offset = 0xED;  // DI_state
  }
  return (tesla_checksum(address, sig, d) + offset) & 0xFF;
}

unsigned int byd_checksum(uint32_t address, const Signal &sig, const std::vector<uint8_t> &d) {
  uint8_t s = 0;
  for (int i = 0; i < d.size() - 1; i++) {
    s += d[i];
  }

  return ~s & 0xFF;
}
