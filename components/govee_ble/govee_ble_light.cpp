#include "govee_ble_light.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include <cinttypes>
#include <cmath>

#ifdef USE_ESP32

namespace esphome::govee_ble {

static const char *const TAG = "govee_ble";

// Govee GATT (H6159)
static const espbt::ESPBTUUID SERVICE_UUID =
    espbt::ESPBTUUID::from_raw("00010203-0405-0607-0809-0a0b0c0d1910");
static const espbt::ESPBTUUID WRITE_UUID =
    espbt::ESPBTUUID::from_raw("00010203-0405-0607-0809-0a0b0c0d2b11");
static const espbt::ESPBTUUID NOTIFY_UUID =
    espbt::ESPBTUUID::from_raw("00010203-0405-0607-0809-0a0b0c0d2b10");

// Timing constants, raised for reliability
static constexpr uint32_t VERIFY_DELAY_MS = 800;       // wait before the color check
static constexpr uint32_t FRAME_SPACING_MS = 100;      // gap between frames
static constexpr uint32_t CONNECT_RETRY_MS = 5000;     // wait between connection attempts
static constexpr uint32_t BOOT_GUARD_MS = 5000;        // ignore state writes while booting
static constexpr uint16_t KELVIN_MIN = 2000;
static constexpr uint16_t KELVIN_MAX = 9000;

// Companion color for white tone (Kelvin), values as used by govee-ble-local / teh-hippo
// 2000..9000 K in 100 K steps (71 entries)
static const uint8_t KELVIN_RGB[][3] = {
    {0xff,0x8d,0x0b}, {0xff,0x92,0x1d}, {0xff,0x98,0x29}, {0xff,0x9d,0x33}, {0xff,0xa2,0x3c}, {0xff,0xa6,0x45}, {0xff,0xaa,0x4d}, {0xff,0xae,0x54},
    {0xff,0xb2,0x5b}, {0xff,0xb6,0x62}, {0xff,0xb9,0x69}, {0xff,0xbd,0x6f}, {0xff,0xc0,0x76}, {0xff,0xc3,0x7c}, {0xff,0xc6,0x82}, {0xff,0xc9,0x87},
    {0xff,0xcb,0x8d}, {0xff,0xce,0x92}, {0xff,0xd0,0x97}, {0xff,0xd3,0x9c}, {0xff,0xd5,0xa1}, {0xff,0xd7,0xa6}, {0xff,0xd9,0xab}, {0xff,0xdb,0xaf},
    {0xff,0xdd,0xb4}, {0xff,0xdf,0xb8}, {0xff,0xe1,0xbc}, {0xff,0xe2,0xc0}, {0xff,0xe4,0xc4}, {0xff,0xe5,0xc8}, {0xff,0xe7,0xcc}, {0xff,0xe8,0xd0},
    {0xff,0xea,0xd3}, {0xff,0xeb,0xd7}, {0xff,0xed,0xda}, {0xff,0xee,0xde}, {0xff,0xef,0xe1}, {0xff,0xf0,0xe4}, {0xff,0xf1,0xe7}, {0xff,0xf3,0xea},
    {0xff,0xf4,0xed}, {0xff,0xf5,0xf0}, {0xff,0xf6,0xf3}, {0xff,0xf7,0xf7}, {0xff,0xf8,0xf8}, {0xff,0xf9,0xfb}, {0xff,0xf9,0xfd}, {0xfe,0xfa,0xff},
    {0xfc,0xf8,0xff}, {0xfa,0xf7,0xff}, {0xf7,0xf5,0xff}, {0xf5,0xf4,0xff}, {0xf3,0xf3,0xff}, {0xf1,0xf1,0xff}, {0xef,0xf0,0xff}, {0xee,0xef,0xff},
    {0xec,0xee,0xff}, {0xea,0xed,0xff}, {0xe9,0xec,0xff}, {0xe7,0xea,0xff}, {0xe5,0xe9,0xff}, {0xe4,0xe9,0xff}, {0xe3,0xe8,0xff}, {0xe1,0xe7,0xff},
    {0xe0,0xe6,0xff}, {0xdf,0xe5,0xff}, {0xdd,0xe4,0xff}, {0xdc,0xe3,0xff}, {0xdb,0xe2,0xff}, {0xda,0xe2,0xff}, {0xd9,0xe1,0xff},
};

Frame GoveeBleLight::build_frame(const uint8_t *payload, size_t len) {
  Frame f{};
  if (len > FRAME_LEN - 1)
    len = FRAME_LEN - 1;
  uint8_t checksum = 0;
  for (size_t i = 0; i < FRAME_LEN - 1; i++) {
    f[i] = i < len ? payload[i] : 0x00;
    checksum ^= f[i];
  }
  f[FRAME_LEN - 1] = checksum;
  return f;
}

void GoveeBleLight::setup() {
  // Connect only on demand, see request_connect_()
}

light::LightTraits GoveeBleLight::get_traits() {
  auto traits = light::LightTraits();
  traits.set_supported_color_modes({light::ColorMode::RGB, light::ColorMode::COLOR_TEMPERATURE});
  traits.set_min_mireds(1000000.0f / KELVIN_MAX);
  traits.set_max_mireds(1000000.0f / KELVIN_MIN);
  return traits;
}

bool GoveeBleLight::is_ready_() const {
  return this->char_handle_ != 0 && this->parent_ != nullptr &&
         this->parent_->state() == espbt::ClientState::ESTABLISHED;
}

void GoveeBleLight::write_state(light::LightState *state) {
  const auto &v = state->current_values;
  bool on = v.is_on() && v.get_brightness() > 0.0f;
  float bri = v.get_brightness();
  // Color without brightness; brightness is sent separately with 33 04
  uint8_t r = (uint8_t) roundf(v.get_red() * 255.0f);
  uint8_t g = (uint8_t) roundf(v.get_green() * 255.0f);
  uint8_t b = (uint8_t) roundf(v.get_blue() * 255.0f);
  uint8_t pct = (uint8_t) roundf(bri * 100.0f);
  if (pct < 1)
    pct = 1;
  uint16_t kelvin = 0;
  if (v.get_color_mode() == light::ColorMode::COLOR_TEMPERATURE && v.get_color_temperature() > 0) {
    float k = 1000000.0f / v.get_color_temperature();
    kelvin = (uint16_t) (roundf(k / 100.0f) * 100);
    if (kelvin < KELVIN_MIN)
      kelvin = KELVIN_MIN;
    if (kelvin > KELVIN_MAX)
      kelvin = KELVIN_MAX;
  }

  // ESPHome restores the light state at boot. That must NOT switch the strip,
  // otherwise the light turns off/on after every ESP restart.
  if (millis() < BOOT_GUARD_MS) {
    this->want_on_ = on;
    this->want_r_ = r;
    this->want_g_ = g;
    this->want_b_ = b;
    this->want_brightness_pct_ = pct;
    this->want_kelvin_ = kelvin;
    return;
  }

  // Only a difference from the last written state counts as an explicit change
  if (r != this->want_r_ || g != this->want_g_ || b != this->want_b_ || kelvin != this->want_kelvin_)
    this->color_touched_ = true;
  if (pct != this->want_brightness_pct_)
    this->brightness_touched_ = true;
  this->want_on_ = on;
  this->want_r_ = r;
  this->want_g_ = g;
  this->want_b_ = b;
  this->want_brightness_pct_ = pct;
  this->want_kelvin_ = kelvin;
  this->verify_formats_ = 0;
  this->verify_at_ = 0;
  if (!this->dirty_)
    this->dirty_since_ = millis();
  this->dirty_ = true;
  this->drop_frames_();  // drop an old, half-sent command
  this->last_activity_ = millis();
  if (kelvin)
    ESP_LOGI(TAG, "New state: %s %u K %u%%", on ? "ON" : "OFF", kelvin, pct);
  else
    ESP_LOGI(TAG, "New state: %s rgb=(%u,%u,%u) %u%%", on ? "ON" : "OFF", r, g, b, pct);

  if (!this->is_ready_())
    this->request_connect_();
}

uint8_t GoveeBleLight::encode_brightness_register(uint8_t pct) {
  // like the Govee app: 1..100 % linear onto register 6..254
  // Formel: (6*100 + (pct-1)*(254-6+3)) / 100  ->  (600 + (pct-1)*251) / 100
  if (pct < 1)
    pct = 1;
  if (pct > 100)
    pct = 100;
  return (uint8_t) ((600 + (pct - 1) * 251) / 100);
}

void GoveeBleLight::push_frame_(const uint8_t *payload, size_t len, uint16_t delay_ms) {
  this->out_delay_[this->out_len_] = delay_ms;
  this->out_[this->out_len_++] = build_frame(payload, len);
}

void GoveeBleLight::drop_frames_() {
  if (this->out_len_ > 0) {
    // build_pending_ already noted these values as sent. Ask for them again, otherwise a color
    // whose frame never left would be lost.
    this->color_touched_ |= this->frames_color_;
    this->brightness_touched_ |= this->frames_brightness_;
    if (this->frames_power_ && this->out_pos_ == 0)
      this->sent_on_ = -1;
  }
  this->out_len_ = 0;
  this->out_pos_ = 0;
}

void GoveeBleLight::build_pending_() {
  this->out_len_ = 0;
  this->out_pos_ = 0;
  uint16_t delay = 0;

  // 1) Send the power command only when the state changes
  bool power_changed = (!this->want_on_ || this->sent_on_ != 1);
  if (power_changed) {
    const uint8_t power[] = {0x33, 0x01, (uint8_t) (this->want_on_ ? 0x01 : 0x00)};
    this->push_frame_(power, sizeof(power));
    delay = this->want_on_ ? (uint16_t) this->power_on_delay_ : 0;
  }
  this->sent_on_ = this->want_on_ ? 1 : 0;
  this->frames_power_ = power_changed;
  this->frames_color_ = this->frames_brightness_ = false;

  // 2) OFF: send nothing else
  if (!this->want_on_)
    return;

  // 3) Send color/brightness when:
  //    - power_changed: only if explicitly changed (the strip restores its last state itself)
  //    - !power_changed (light was already on):
  //        * sent_color_valid_: only on an actual change
  //        * !sent_color_valid_: the user chose new values explicitly (dirty_=true) -> SEND
  bool color_changed = false;
  bool brightness_changed = false;

  if (!power_changed) {
    if (this->sent_color_valid_) {
      // Light was already on and the strip state is known -> send only on change
      if (this->want_kelvin_) {
        color_changed = (this->want_kelvin_ != this->sent_kelvin_);
      } else {
        color_changed = (this->want_r_ != this->sent_r_ ||
                         this->want_g_ != this->sent_g_ ||
                         this->want_b_ != this->sent_b_);
      }
      brightness_changed = (this->want_brightness_pct_ != this->sent_brightness_pct_);
      // Touched but equal: dropped before sending, or refused by the strip in this color format
      color_changed |= this->color_touched_;
      brightness_changed |= this->brightness_touched_;
    } else {
      // Light was already on but the strip state is unknown (e.g. after a reconnect).
      // The user chose new values explicitly (dirty_ is true) -> send.
      color_changed = true;
      brightness_changed = true;
    }
  }
  else {
    // Just switched on: the strip restores its last state itself.
    // Only what was explicitly changed while switching on is sent (like the HA integration).
    color_changed = this->color_touched_;
    brightness_changed = this->brightness_touched_;
  }
  this->color_touched_ = false;
  this->brightness_touched_ = false;
  this->frames_color_ = color_changed;
  this->frames_brightness_ = brightness_changed;

  // Send color if changed
  if (color_changed) {
    uint8_t r = this->want_r_, g = this->want_g_, b = this->want_b_;
    const uint16_t k = this->want_kelvin_;
    uint8_t cr = 0, cg = 0, cb = 0;
    if (k) {
      const uint8_t *rgb = KELVIN_RGB[(k - KELVIN_MIN) / 100];
      cr = rgb[0];
      cg = rgb[1];
      cb = rgb[2];
    }

    if (this->color_cmd_ == 0x15) {
      if (k) { r = cr; g = cg; b = cb; }
      const uint8_t color[] = {0x33, 0x05, 0x15, 0x01, r, g, b, 0, 0, 0, 0, 0, 0xFF, 0xFF};
      this->push_frame_(color, sizeof(color), delay);
    } else if (this->color_cmd_ == 0x0D) {
      if (k) {
        const uint8_t color[] = {
          0x33, 0x05, 0x0D,
          cr, cg, cb,
          (uint8_t) (k >> 8), (uint8_t) (k & 0xFF),
          cr, cg, cb
        };
        this->push_frame_(color, sizeof(color), delay);
      } else {
        const uint8_t color[] = {0x33, 0x05, 0x0D, r, g, b, 0, 0, 0, 0, 0};
        this->push_frame_(color, sizeof(color), delay);
      }
    } else {  // 0x02
      if (k) {
        const uint8_t color[] = {
          0x33, 0x05, 0x02,
          0xFF, 0xFF, 0xFF, 0x01,
          cr, cg, cb
        };
        this->push_frame_(color, sizeof(color), delay);
      } else {
        const uint8_t color[] = {0x33, 0x05, 0x02, r, g, b, 0, 0, 0, 0};
        this->push_frame_(color, sizeof(color), delay);
      }
    }
    // Gesendete Werte merken
    this->sent_r_ = this->want_r_;
    this->sent_g_ = this->want_g_;
    this->sent_b_ = this->want_b_;
    this->sent_kelvin_ = this->want_kelvin_;
    this->sent_color_valid_ = true;
    delay = 0;  // no extra wait before brightness after a color command
  }

  // Send brightness if changed
  if (brightness_changed) {
    const uint8_t raw = this->brightness_register_ ? encode_brightness_register(this->want_brightness_pct_)
                                                   : this->want_brightness_pct_;
    const uint8_t bri[] = {0x33, 0x04, raw};
    this->push_frame_(bri, sizeof(bri));
    this->sent_brightness_pct_ = this->want_brightness_pct_;
    this->sent_color_valid_ = true;
  }
}

void GoveeBleLight::request_connect_() {
  if (this->parent_ == nullptr)
    return;
  const uint32_t now = millis();
  if (this->parent_->state() != espbt::ClientState::IDLE)
    return;  // verbindet bereits / trennt gerade
  if (this->last_connect_attempt_ != 0 && now - this->last_connect_attempt_ < CONNECT_RETRY_MS)
    return;
  this->last_connect_attempt_ = now;
  ESP_LOGI(TAG, "Connecting to Govee %s ...", this->parent_->address_str());
  this->parent_->connect();
}

void GoveeBleLight::send_frame_(const Frame &frame) {
  esp_err_t err = esp_ble_gattc_write_char(this->parent_->get_gattc_if(), this->parent_->get_conn_id(),
                                           this->char_handle_, FRAME_LEN, const_cast<uint8_t *>(frame.data()),
                                           ESP_GATT_WRITE_TYPE_NO_RSP, ESP_GATT_AUTH_REQ_NONE);
  if (err != ESP_OK) {
    ESP_LOGW(TAG, "Write error %d", err);
  } else {
#if ESPHOME_LOG_LEVEL >= ESPHOME_LOG_LEVEL_VERBOSE
    char hex[FRAME_LEN * 3 + 1];
    ESP_LOGV(TAG, "TX %s", format_hex_pretty_to(hex, frame.data(), FRAME_LEN, ' '));
#endif
  }
  this->last_send_ = millis();
}

void GoveeBleLight::loop() {
  const uint32_t now = millis();

  if (!this->is_ready_()) {
    if (this->dirty_ || this->out_len_ > 0) {
      if (now - this->dirty_since_ > this->command_timeout_) {
        ESP_LOGW(TAG, "Strip unreachable, command dropped");
        this->dirty_ = false;
        this->out_len_ = 0;
      } else {
        this->request_connect_();
      }
    }
    return;
  }

  // Query firmware/hardware once as soon as notifications are active
  if (this->info_step_ > 0 && this->notify_handle_ != 0 && !this->parent_->notify_registration_pending() &&
      now - this->connected_at_ >= 300 && now - this->last_send_ >= FRAME_SPACING_MS) {
    if (this->info_step_ == 1) {
      static const uint8_t fw[] = {0xAA, 0x06};
      this->send_frame_(build_frame(fw, sizeof(fw)));
      this->info_step_ = 2;
    } else {
      static const uint8_t hw[] = {0xAA, 0x07, 0x03};
      this->send_frame_(build_frame(hw, sizeof(hw)));
      this->info_step_ = 0;
    }
    return;
  }

  // Neuen Befehl in Frames umsetzen
  if (this->dirty_ && this->out_len_ == 0) {
    this->build_pending_();
    this->dirty_ = false;
  }

  // Send frames with a gap
  if (this->out_pos_ < this->out_len_) {
    if (now - this->last_send_ >= FRAME_SPACING_MS + this->out_delay_[this->out_pos_]) {
      this->send_frame_(this->out_[this->out_pos_++]);
      this->last_activity_ = now;
      if (this->out_pos_ >= this->out_len_) {
        this->out_len_ = this->out_pos_ = 0;
        // Verify the color (only if notifications are possible)
        if (this->want_on_ && this->notify_handle_ != 0) {
          this->verify_at_ = now + VERIFY_DELAY_MS;
          this->verify_tries_ = 0;
        }
      }
    }
    return;
  }

  // Color check: ask the strip for its current mode/color (AA 05 01)
  if (this->verify_at_ != 0 && (int32_t) (now - this->verify_at_) >= 0) {
    if (this->verify_tries_ >= 3) {
      ESP_LOGW(TAG, "No answer to color query, color not verified");
      this->verify_at_ = 0;
    } else {
      static const uint8_t q[] = {0xAA, 0x05, 0x01};
      this->send_frame_(build_frame(q, sizeof(q)));
      this->verify_tries_++;
      this->verify_at_ = now + 500;
    }
    return;
  }

  // Keep-Alive, solange verbunden (AA 01 = Power Query)
  if (now - this->last_send_ >= this->keep_alive_interval_) {
    static const uint8_t ka[] = {0xAA, 0x01};
    this->send_frame_(build_frame(ka, sizeof(ka)));
  }

  // Disconnect after idle so that HA and the app can use the strip over BLE
  if (this->idle_timeout_ > 0 && now - this->last_activity_ >= this->idle_timeout_) {
    ESP_LOGI(TAG, "Idle, disconnecting BLE");
    this->parent_->disconnect();
  }
}

void GoveeBleLight::gattc_event_handler(esp_gattc_cb_event_t event, esp_gatt_if_t gattc_if,
                                        esp_ble_gattc_cb_param_t *param) {
  switch (event) {
    case ESP_GATTC_SEARCH_CMPL_EVT: {
      auto *chr = this->parent_->get_characteristic(SERVICE_UUID, WRITE_UUID);
      if (chr == nullptr) {
        ESP_LOGW(TAG, "Govee write characteristic not found, wrong device?");
        this->status_set_warning();
        break;
      }
      this->char_handle_ = chr->handle;
      auto *nchr = this->parent_->get_characteristic(SERVICE_UUID, NOTIFY_UUID);
      if (nchr != nullptr) {
        this->notify_handle_ = nchr->handle;
        if (this->parent_->register_for_notify(nchr->handle) != ESP_OK)
          ESP_LOGW(TAG, "Could not enable notifications");
      } else {
        ESP_LOGW(TAG, "Notify characteristic not found, color cannot be verified");
      }
      this->node_state = espbt::ClientState::ESTABLISHED;
      this->last_activity_ = millis();
      this->last_send_ = 0;
      this->status_clear_warning();
      ESP_LOGI(TAG, "Connected, handle 0x%04x", this->char_handle_);
      this->info_step_ = this->info_logged_ ? 0 : 1;  // Firmware/Hardware einmalig abfragen
      this->connected_at_ = millis();
      // After a (re)connect always send the full wanted state
      if (this->out_len_ > 0) {
        this->out_pos_ = 0;
      } else if (this->dirty_) {
        // If dirty_ but out_len_==0: build_pending_ runs in the next loop()
      }
      break;
    }
    case ESP_GATTC_DISCONNECT_EVT:
    case ESP_GATTC_CLOSE_EVT:
      if (this->char_handle_ != 0)
        ESP_LOGI(TAG, "BLE disconnected");
      this->char_handle_ = 0;
      this->notify_handle_ = 0;
      this->verify_at_ = 0;
      this->sent_color_valid_ = false;  // color state unknown after disconnect
      // resend a half-sent command completely on the next connect
      if (this->out_len_ > 0) {
        this->drop_frames_();
        this->dirty_ = true;
        this->dirty_since_ = millis();
      }
      this->sent_on_ = -1;  // strip state unknown afterwards (app/HA)
      break;
    case ESP_GATTC_NOTIFY_EVT:
      if (param->notify.handle == this->notify_handle_ && param->notify.value_len > 0)
        this->handle_notify_(param->notify.value, param->notify.value_len);
      break;
    default:
      break;
  }
}

void GoveeBleLight::handle_notify_(const uint8_t *d, uint16_t len) {
#if ESPHOME_LOG_LEVEL >= ESPHOME_LOG_LEVEL_DEBUG
  {
    char hex[FRAME_LEN * 3 + 1];
    ESP_LOGD(TAG, "RX %s", format_hex_pretty_to(hex, d, len < FRAME_LEN ? len : FRAME_LEN, ' '));
  }
#endif
  if (len < 4 || d[0] != 0xAA)
    return;
  switch (d[1]) {
    case 0x06: {  // Firmware als ASCII
      char s[18] = {0};
      for (int i = 0; i < 17 && 2 + i < len && d[2 + i] >= 0x20 && d[2 + i] < 0x7F; i++)
        s[i] = (char) d[2 + i];
      ESP_LOGI(TAG, "Firmware: %s", s);
      this->info_logged_ = true;
      break;
    }
    case 0x07: {  // Hardware: 1 byte prefix, then ASCII
      char s[17] = {0};
      for (int i = 0; i < 16 && 3 + i < len && d[3 + i] >= 0x20 && d[3 + i] < 0x7F; i++)
        s[i] = (char) d[3 + i];
      ESP_LOGI(TAG, "Hardware: %s", s);
      this->info_logged_ = true;
      break;
    }
    case 0x05: {  // current mode + color
      uint8_t off = 2;
      if (d[2] == 0x01 && len > 3 && (d[3] == 0x02 || d[3] == 0x0D || d[3] == 0x15))
        off = 3;  // manche Firmware wiederholt den Selektor
      if (off + 3 < len)
        this->check_color_reply_(d[off], d[off + 1], d[off + 2], d[off + 3]);
      break;
    }
    default:
      break;
  }
}

static bool close_to(uint8_t a, uint8_t b) { return (a > b ? a - b : b - a) <= 12; }

void GoveeBleLight::check_color_reply_(uint8_t mode, uint8_t r, uint8_t g, uint8_t b) {
  if (this->verify_at_ == 0)
    return;  // no check requested
  this->verify_at_ = 0;
  ESP_LOGI(TAG, "Strip reports mode 0x%02X, color (%u,%u,%u)", mode, r, g, b);
  bool ok;
  if (this->want_kelvin_) {
    ok = mode == this->color_cmd_;  // for white tone the right mode is enough
  } else {
    ok = mode == this->color_cmd_ && close_to(r, this->want_r_) && close_to(g, this->want_g_) &&
         close_to(b, this->want_b_);
  }
  if (ok) {
    ESP_LOGI(TAG, "Color confirmed (format 0x%02X)", this->color_cmd_);
    // Remember the strip's actual values for change detection
    this->sent_r_ = this->want_r_;
    this->sent_g_ = this->want_g_;
    this->sent_b_ = this->want_b_;
    this->sent_kelvin_ = this->want_kelvin_;
    this->sent_brightness_pct_ = this->want_brightness_pct_;
    this->sent_color_valid_ = true;
    return;
  }
  if (!this->auto_color_ || this->color_cmd_ == 0x15) {
    ESP_LOGW(TAG, "Color NOT applied, auto_color is off or format is 0x15");
    return;
  }
  // Auto-detect: try both formats (0x02 and 0x0D)
  // verify_formats_ counts how often we switched (max 2 = both tried)
  if (this->verify_formats_ >= 2) {
    ESP_LOGW(TAG, "Color not applied with any format (tried 02 and 0d)");
    return;
  }
  // Wechsel: 0x02 <-> 0x0D
  this->verify_formats_++;
  this->color_cmd_ = this->color_cmd_ == 0x02 ? 0x0D : 0x02;
  ESP_LOGW(TAG, "Color not applied, switching to format 0x%02X and resending", this->color_cmd_);
  // Resend the color, which already counts as sent
  this->color_touched_ = true;
  this->dirty_ = true;
  this->dirty_since_ = millis();
  this->last_activity_ = millis();
}

void GoveeBleLight::dump_config() {
  ESP_LOGCONFIG(TAG,
                "Govee BLE Light:\n"
                "  MAC: %s\n"
                "  Color command: 0x%02X%s\n"
                "  Brightness: %s\n"
                "  Idle timeout: %" PRIu32 " ms",
                this->parent_ ? this->parent_->address_str() : "?", this->color_cmd_, this->auto_color_ ? " (auto)" : "",
                this->brightness_register_ ? "Register 6-254" : "Percent 1-100",
                this->idle_timeout_);
}

}  // namespace esphome::govee_ble

#endif  // USE_ESP32