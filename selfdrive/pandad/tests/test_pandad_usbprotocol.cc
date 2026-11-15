#define CATCH_CONFIG_MAIN
#define CATCH_CONFIG_ENABLE_BENCHMARKING

#include <iomanip>
#include <sstream>

#include "catch2/catch.hpp"
#include "cereal/messaging/messaging.h"
#include "common/util.h"
#include "selfdrive/pandad/panda.h"
#include "selfdrive/pandad/pandad.cc"

// runs the SPI code against FakeSpiPanda instead of the SPI device
namespace util {
int fake_spi_ioctl(int fd, unsigned long request, void *argp);
}
#define file_exists(path) file_exists("/dev/null")
#define open(path, flags) open("/dev/null", flags)
#define safe_ioctl fake_spi_ioctl
#include "selfdrive/pandad/spi.cc"
#undef file_exists
#undef open
#undef safe_ioctl

const std::string FAKE_SPI_SERIAL(24, '0');

struct FakeSpiPanda {
  bool garble_length = false;
  bool silent = false;

  health_t health = {};

  int transfer(const spi_ioc_transfer &t);

private:
  std::string response;
};

int FakeSpiPanda::transfer(const spi_ioc_transfer &t) {
  const uint8_t *tx = (const uint8_t *)t.tx_buf;
  uint8_t *rx = (uint8_t *)t.rx_buf;

  if (silent) {
    rx[0] = 0;
  } else if (!response.empty()) {
    memcpy(rx, response.data(), response.size());
    if (garble_length) {
      ((spi_resp_header *)rx)->len = 0xFFFF;
      garble_length = false;
    }
    response.clear();
  } else {
    rx[0] = SPI_SLAVE_READY;
    if (tx[0] == SPI_POLL) {
      return t.len;
    }

    spi_header header;
    memcpy(&header, tx, sizeof(header));
    const uint8_t *request = tx + sizeof(header);

    std::string data(header.rx_len - sizeof(spi_resp_header) - SPI_CRC_SIZE, '\0');
    if (header.endpoint == 0 && request[0] == 0xdc) {
      health.safety_mode_pkt = ((const ControlPacket_t *)request)->param1;
    } else if (header.endpoint == 0 && request[0] == 0xd2) {
      data.assign((const char *)&health, sizeof(health));
    } else if (header.endpoint == 0x81) {
      // one CAN frame with no data
      data.assign(sizeof(can_header), '\0');
    }

    spi_resp_header resp = {.status = SPI_ACK, .id = header.id, .len = (uint16_t)data.size()};
    response.assign((const char *)&resp, sizeof(resp));
    response += data;
    response.resize(response.size() + SPI_CRC_SIZE);
    put_crc((uint8_t *)response.data(), response.size() - SPI_CRC_SIZE);
  }
  return t.len;
}

FakeSpiPanda fake_spi_panda;

int util::fake_spi_ioctl(int fd, unsigned long request, void *argp) {
  if (request != SPI_IOC_MESSAGE(1)) {
    return 0;
  }
  return fake_spi_panda.transfer(*(spi_ioc_transfer *)argp);
}

struct PandaTest : public Panda {
  PandaTest(uint32_t bus_offset, int can_list_size, cereal::PandaState::PandaType hw_type);
  void test_can_send();
  void test_can_recv(uint32_t chunk_size = 0);
  void test_chunked_can_recv();

  std::map<int, std::string> test_data;
  int can_list_size = 0;
  int total_pakets_size = 0;
  MessageBuilder msg;
  capnp::List<cereal::CanData>::Reader can_data_list;
};

PandaTest::PandaTest(uint32_t bus_offset_, int can_list_size, cereal::PandaState::PandaType hw_type) : can_list_size(can_list_size), Panda(bus_offset_) {
  this->hw_type = hw_type;
  int data_limit = ((hw_type == cereal::PandaState::PandaType::RED_PANDA) ? std::size(dlc_to_len) : 8);
  // prepare test data
  for (int i = 0; i < data_limit; ++i) {
    std::random_device rd;
    std::independent_bits_engine<std::default_random_engine, CHAR_BIT, unsigned char> rbe(rd());

    int data_len = dlc_to_len[i];
    std::string bytes(data_len, '\0');
    std::generate(bytes.begin(), bytes.end(), std::ref(rbe));
    test_data[data_len] = bytes;
  }

  // generate can messages for this panda
  auto can_list = msg.initEvent().initSendcan(can_list_size);
  for (uint8_t i = 0; i < can_list_size; ++i) {
    auto can = can_list[i];
    uint32_t id = util::random_int(0, std::size(dlc_to_len) - 1);
    const std::string &dat = test_data[dlc_to_len[id]];
    can.setAddress(i);
    can.setSrc(util::random_int(0, 2) + bus_offset);
    can.setDat(kj::ArrayPtr((uint8_t *)dat.data(), dat.size()));
    total_pakets_size += sizeof(can_header) + dat.size();
  }

  can_data_list = can_list.asReader();
  INFO("test " << can_list_size << " packets, total size " << total_pakets_size);
}

void PandaTest::test_can_send() {
  std::vector<uint8_t> unpacked_data;
  this->pack_can_buffer(can_data_list, [&](uint8_t *chunk, size_t size) {
    unpacked_data.insert(unpacked_data.end(), chunk, &chunk[size]);
  });
  REQUIRE(unpacked_data.size() == total_pakets_size);

  int cnt = 0;
  INFO("test can message integrity");
  for (int pos = 0, pckt_len = 0; pos < unpacked_data.size(); pos += pckt_len) {
    can_header header;
    memcpy(&header, &unpacked_data[pos], sizeof(can_header));
    const uint8_t data_len = dlc_to_len[header.data_len_code];
    pckt_len = sizeof(can_header) + data_len;

    REQUIRE(header.addr == cnt);
    REQUIRE(test_data.find(data_len) != test_data.end());
    const std::string &dat = test_data[data_len];
    REQUIRE(memcmp(dat.data(), &unpacked_data[pos + sizeof(can_header)], dat.size()) == 0);
    ++cnt;
  }
  REQUIRE(cnt == can_list_size);
}

void PandaTest::test_can_recv(uint32_t rx_chunk_size) {
  std::vector<can_frame> frames;
  this->pack_can_buffer(can_data_list, [&](uint8_t *data, uint32_t size) {
    if (rx_chunk_size == 0) {
      REQUIRE(this->unpack_can_buffer(data, size, frames));
    } else {
      this->receive_buffer_size = 0;
      uint32_t pos = 0;

      while (pos < size) {
        uint32_t chunk_size = std::min(rx_chunk_size, size - pos);
        memcpy(&this->receive_buffer[this->receive_buffer_size], &data[pos], chunk_size);
        this->receive_buffer_size += chunk_size;
        pos += chunk_size;

        REQUIRE(this->unpack_can_buffer(this->receive_buffer, this->receive_buffer_size, frames));
      }
    }
  });

  REQUIRE(frames.size() == can_list_size);
  for (int i = 0; i < frames.size(); ++i) {
    REQUIRE(frames[i].address == i);
    REQUIRE(test_data.find(frames[i].dat.size()) != test_data.end());
    const std::string &dat = test_data[frames[i].dat.size()];
    REQUIRE(memcmp(dat.data(), frames[i].dat.data(), dat.size()) == 0);
  }
}

TEST_CASE("CAN received after a failed SPI send") {
  fake_spi_panda = {};
  Panda panda(FAKE_SPI_SERIAL);

  MessageBuilder msg;
  capnp::List<cereal::CanData>::Builder can_list = msg.initEvent().initSendcan(1);
  fake_spi_panda.silent = true;
  panda.can_send(can_list.asReader());
  fake_spi_panda.silent = false;

  std::vector<can_frame> frames;
  REQUIRE(panda.can_receive(frames));
  REQUIRE(frames.size() == 1);
}

TEST_CASE("garbled SPI answer length") {
  fake_spi_panda = {};
  fake_spi_panda.health.ignition_line_pkt = 1;
  Panda panda(FAKE_SPI_SERIAL);

  fake_spi_panda.garble_length = true;
  std::optional<health_t> health = panda.get_state();

  REQUIRE(health.has_value());
  REQUIRE(health->ignition_line_pkt == 1);
}

TEST_CASE("safety mode with the car on") {
  auto [is_onroad, expected] = GENERATE(table<bool, cereal::CarParams::SafetyModel>({
    {false, cereal::CarParams::SafetyModel::NO_OUTPUT},
    {true, cereal::CarParams::SafetyModel::TOYOTA},
  }));

  fake_spi_panda = {};
  fake_spi_panda.health.ignition_line_pkt = 1;
  fake_spi_panda.health.safety_mode_pkt = (uint8_t)cereal::CarParams::SafetyModel::TOYOTA;
  Panda panda(FAKE_SPI_SERIAL);
  PubMaster pm({"pandaStates"});

  send_panda_states(&pm, {&panda}, is_onroad, false);

  REQUIRE(fake_spi_panda.health.safety_mode_pkt == (uint8_t)expected);
}

TEST_CASE("send/recv CAN 2.0 packets") {
  auto bus_offset = GENERATE(0, 4);
  auto can_list_size = GENERATE(1, 3, 5, 10, 30, 60, 100, 200);
  PandaTest test(bus_offset, can_list_size, cereal::PandaState::PandaType::DOS);

  SECTION("can_send") {
    test.test_can_send();
  }
  SECTION("can_receive") {
    test.test_can_recv();
  }
  SECTION("chunked_can_receive") {
    test.test_can_recv(0x40);
  }
}

TEST_CASE("send/recv CAN FD packets") {
  auto bus_offset = GENERATE(0, 4);
  auto can_list_size = GENERATE(1, 3, 5, 10, 30, 60, 100, 200);
  PandaTest test(bus_offset, can_list_size, cereal::PandaState::PandaType::RED_PANDA);

  SECTION("can_send") {
    test.test_can_send();
  }
  SECTION("can_receive") {
    test.test_can_recv();
  }
  SECTION("chunked_can_receive") {
    test.test_can_recv(0x40);
  }
}
