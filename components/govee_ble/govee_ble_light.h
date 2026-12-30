#pragma once

#include "esphome/core/component.h"
#include "esphome/components/ble_client/ble_client.h"
#include "esphome/components/light/light_output.h"
#include "esphome/components/light/light_state.h"

#ifdef USE_ESP32
#include <esp_gattc_api.h>
#include <array>
#include <cstdint>

namespace esphome::govee_ble {

namespace espbt = esphome::esp32_ble_tracker;

static constexpr size_t FRAME_LEN = 20;
using Frame = std::array<uint8_t, FRAME_LEN>;

/// RGB light that controls a Govee strip directly over BLE.
/// Connects only on demand and disconnects after `idle_timeout`, so that
/// Home Assistant and the Govee app can still reach the strip over BLE.
class GoveeBleLight : public light::LightOutput, public ble_client::BLEClientNode, public Component {
 public:
  void setup() override;
  void loop() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::DATA; }

  light::LightTraits get_traits() override;
  void setup_state(light::LightState *state) override { this->state_ = state; }
  void write_state(light::LightState *state) override;

  void gattc_event_handler(esp_gattc_cb_event_t event, esp_gatt_if_t gattc_if,
                           esp_ble_gattc_cb_param_t *param) override;

  void set_color_command(uint8_t cmd) {
    this->color_cmd_ = cmd;
    this->auto_color_ = false;
  }
  /// Detect the color format: send the color, verify by query, switch 02 <-> 0d if needed
  void set_auto_color(bool a) { this->auto_color_ = a; }
  uint8_t get_color_command() const { return this->color_cmd_; }
  /// Helligkeitsskala: true = Register 6..254 (Original-Controller, z. B. HW 1.00.xx),
  /// false = Prozent 1..100 (neuere Controller).
  void set_brightness_register(bool reg) { this->brightness_register_ = reg; }
  /// Alt: 255 = Register, 100 = Prozent
  void set_brightness_max(uint16_t max) { this->brightness_register_ = max != 100; }
  void set_power_on_delay(uint32_t ms) { this->power_on_delay_ = ms; }
  void set_idle_timeout(uint32_t ms) { this->idle_timeout_ = ms; }
  void set_keep_alive_interval(uint32_t ms) { this->keep_alive_interval_ = ms; }
  void set_command_timeout(uint32_t ms) { this->command_timeout_ = ms; }

  /// Pad the frame with 0x00 to 19 bytes and append the XOR checksum.
  static Frame build_frame(const uint8_t *payload, size_t len);

 protected:
  bool is_ready_() const;
  void request_connect_();
  void send_frame_(const Frame &frame);
  void build_pending_();
  void drop_frames_();
  void handle_notify_(const uint8_t *data, uint16_t len);
  void check_color_reply_(uint8_t mode, uint8_t r, uint8_t g, uint8_t b);
  void push_frame_(const uint8_t *payload, size_t len, uint16_t delay_ms = 0);
  static uint8_t encode_brightness_register(uint8_t pct);

  light::LightState *state_{nullptr};
  uint8_t color_cmd_{0x0D};
  bool brightness_register_{false};
  uint32_t power_on_delay_{300};
  uint32_t idle_timeout_{60000};
  uint32_t keep_alive_interval_{2000};
  uint32_t command_timeout_{30000};

  uint16_t char_handle_{0};
  uint16_t notify_handle_{0};
  bool auto_color_{false};
  bool info_logged_{false};
  uint8_t info_step_{0};
  uint32_t connected_at_{0};
  // Color check: after sending, ask the strip which color it has
  uint32_t verify_at_{0};      // 0 = no check scheduled
  uint8_t verify_tries_{0};
  uint8_t verify_formats_{0};  // number of formats already tried for this command

  // Last wanted state. New commands overwrite old ones (no queue, so fast
  // clicks are not replayed).
  bool dirty_{false};
  uint32_t dirty_since_{0};
  bool want_on_{false};
  uint8_t want_r_{255}, want_g_{255}, want_b_{255};
  uint8_t want_brightness_pct_{100};
  uint16_t want_kelvin_{0};  // 0 = RGB, otherwise white tone in Kelvin
  // Power state last sent to the strip (-1 = unknown)
  int8_t sent_on_{-1};
  // Last sent color values (for change detection)
  uint8_t sent_r_{255}, sent_g_{255}, sent_b_{255};
  uint8_t sent_brightness_pct_{100};
  uint16_t sent_kelvin_{0};
  bool color_touched_{false};       // color changed since the frames were last built
  bool brightness_touched_{false};
  bool sent_color_valid_{false};  // true only after the first successful send

  // Ausgehende Frames des aktuellen Befehls
  std::array<Frame, 5> out_{};
  std::array<uint16_t, 5> out_delay_{};  // Wartezeit vor dem jeweiligen Frame
  uint8_t out_len_{0};
  uint8_t out_pos_{0};
  // What the frames in out_ contain
  bool frames_power_{false};
  bool frames_color_{false};
  bool frames_brightness_{false};

  uint32_t last_send_{0};
  uint32_t last_activity_{0};
  uint32_t last_connect_attempt_{0};
};

}  // namespace esphome::govee_ble

#endif  // USE_ESP32
