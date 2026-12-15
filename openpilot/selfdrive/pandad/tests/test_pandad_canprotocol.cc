#include <climits>

#include "common/tests/native_test.h"
#include "openpilot/cereal/messaging/messaging.h"
#include "selfdrive/pandad/panda.h"

struct PandaTest : public Panda {
  PandaTest(int can_list_size, cereal::PandaState::PandaType hw_type);
  void test_can_send();
  void test_can_recv(uint32_t chunk_size = 0);
  void test_chunked_can_recv();

  // FrogPilot variables
  void test_can_fd_kit();

  std::map<int, std::string> test_data;
  int can_list_size = 0;
  int total_pakets_size = 0;
  MessageBuilder msg;
  capnp::List<cereal::CanData>::Reader can_data_list;
};

PandaTest::PandaTest(int can_list_size_, cereal::PandaState::PandaType hw_type_) : can_list_size(can_list_size_), Panda() {
  this->hw_type = hw_type_;
  int data_limit = ((hw_type == cereal::PandaState::PandaType::RED_PANDA) ? std::size(dlc_to_len) : 8);
  // prepare test data
  for (int i = 0; i < data_limit; ++i) {
    int data_len = dlc_to_len[i];
    std::string bytes(data_len, '\0');
    for (int j = 0; j < data_len; ++j) bytes[j] = static_cast<char>((i * 31 + j) & 0xff);
    test_data[data_len] = bytes;
  }

  // generate can messages for this panda
  auto can_list = msg.initEvent().initSendcan(can_list_size);
  for (uint8_t i = 0; i < can_list_size; ++i) {
    auto can = can_list[i];
    uint32_t id = i % data_limit;
    const std::string &dat = test_data[dlc_to_len[id]];
    can.setAddress(i);
    can.setSrc(i % 3);
    can.setDat(kj::ArrayPtr((uint8_t *)dat.data(), dat.size()));
    total_pakets_size += sizeof(can_header) + dat.size();
  }

  can_data_list = can_list.asReader();
}

void PandaTest::test_can_send() {
  std::vector<uint8_t> unpacked_data;
  this->pack_can_buffer(can_data_list, [&](uint8_t *chunk, size_t size) {
    unpacked_data.insert(unpacked_data.end(), chunk, &chunk[size]);
  });
  CHECK(unpacked_data.size() == total_pakets_size);

  int cnt = 0;
  for (int pos = 0, pckt_len = 0; pos < unpacked_data.size(); pos += pckt_len) {
    can_header header;
    memcpy(&header, &unpacked_data[pos], sizeof(can_header));
    const uint8_t data_len = dlc_to_len[header.data_len_code];
    pckt_len = sizeof(can_header) + data_len;

    CHECK(header.addr == cnt);
    CHECK(test_data.find(data_len) != test_data.end());
    const std::string &dat = test_data[data_len];
    CHECK(memcmp(dat.data(), &unpacked_data[pos + sizeof(can_header)], dat.size()) == 0);
    ++cnt;
  }
  CHECK(cnt == can_list_size);
}

void PandaTest::test_can_recv(uint32_t rx_chunk_size) {
  std::vector<can_frame> frames;
  this->pack_can_buffer(can_data_list, [&](uint8_t *data, uint32_t size) {
    if (rx_chunk_size == 0) {
      CHECK(this->unpack_can_buffer(data, size, frames));
    } else {
      this->receive_buffer_size = 0;
      uint32_t pos = 0;

      while (pos < size) {
        uint32_t chunk_size = std::min(rx_chunk_size, size - pos);
        memcpy(&this->receive_buffer[this->receive_buffer_size], &data[pos], chunk_size);
        this->receive_buffer_size += chunk_size;
        pos += chunk_size;

        CHECK(this->unpack_can_buffer(this->receive_buffer, this->receive_buffer_size, frames));
      }
    }
  });

  CHECK(frames.size() == can_list_size);
  for (int i = 0; i < frames.size(); ++i) {
    CHECK(frames[i].address == i);
    CHECK(test_data.find(frames[i].dat.size()) != test_data.end());
    const std::string &dat = test_data[frames[i].dat.size()];
    CHECK(memcmp(dat.data(), frames[i].dat.data(), dat.size()) == 0);
  }
}

void test_can_protocol() {
  for (auto hw_type : {cereal::PandaState::PandaType::DOS, cereal::PandaState::PandaType::RED_PANDA}) {
    for (int can_list_size : {1, 3, 5, 10, 30, 60, 100, 200}) {
      PandaTest send_test(can_list_size, hw_type);
      send_test.test_can_send();

      PandaTest receive_test(can_list_size, hw_type);
      receive_test.test_can_recv();

      PandaTest chunked_receive_test(can_list_size, hw_type);
      chunked_receive_test.test_can_recv(0x40);
    }
  }

  // FrogPilot variables
  PandaTest can_fd_kit_test(3, cereal::PandaState::PandaType::RED_PANDA);
  can_fd_kit_test.test_can_fd_kit();
}

// FrogPilot variables
struct TestHandle : public PandaCommsHandle {
  int control_write(uint8_t request, uint16_t param1, uint16_t param2, unsigned int timeout) {
    safety_model = param1;

    return 0;
  }

  int control_read(uint8_t request, uint16_t param1, uint16_t param2, unsigned char *data, uint16_t length, unsigned int timeout) {
    return 0;
  }

  int bulk_write(unsigned char endpoint, unsigned char *data, int length, unsigned int timeout) {
    can_header header;

    for (int pos = 0; pos < length; pos += sizeof(can_header) + dlc_to_len[header.data_len_code]) {
      memcpy(&header, &data[pos], sizeof(can_header));
      sent_buses.push_back(header.bus);
    }

    return length;
  }

  int bulk_read(unsigned char endpoint, unsigned char *data, int length, unsigned int timeout) {
    return 0;
  }

  uint16_t safety_model = 0;

  std::vector<int> sent_buses;
};

void PandaTest::test_can_fd_kit() {
  device_panda.reset(new Panda());

  for (auto [safety_model, safety_param] : {
    std::pair(cereal::CarParams::SafetyModel::ELM327, 0),
    std::pair(cereal::CarParams::SafetyModel::ELM327, 1),
    std::pair(cereal::CarParams::SafetyModel::HYUNDAI_CANFD, 0),
  }) {
    TestHandle *car_handle = new TestHandle();
    TestHandle *device_handle = new TestHandle();
    handle.reset(car_handle);
    device_panda->handle.reset(device_handle);

    set_safety_model(safety_model, safety_param);
    can_send(can_data_list);

    CHECK(car_handle->safety_model == (uint16_t)safety_model);
    if (safety_model == cereal::CarParams::SafetyModel::ELM327 && safety_param == 0) {
      CHECK(car_handle->sent_buses == std::vector<int>({0, 2}));
      CHECK(device_handle->safety_model == (uint16_t)cereal::CarParams::SafetyModel::ELM327);
      CHECK(device_handle->sent_buses == std::vector<int>({1}));
    } else {
      CHECK(car_handle->sent_buses == std::vector<int>({0, 1, 2}));
      CHECK(device_handle->safety_model == (uint16_t)cereal::CarParams::SafetyModel::NO_OUTPUT);
      CHECK(device_handle->sent_buses.empty());
    }
  }
}

int main() {
  return run_native_test(test_can_protocol);
}
