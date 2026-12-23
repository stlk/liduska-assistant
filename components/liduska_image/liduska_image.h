#pragma once

#include <memory>
#include <mutex>

#include <esp_timer.h>

#include "esphome/components/display/display.h"
#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/core/component.h"

namespace esphome::liduska_image {

static constexpr int WIDTH = 128;
static constexpr int HEIGHT = 64;
static constexpr size_t FRAME_BYTES = WIDTH * HEIGHT / 8;
static constexpr int MAX_FPS = 30;

// Milliseconds since boot. 64-bit, unlike millis(), which wraps after 49.7 days
inline uint64_t now_ms() { return (uint64_t) esp_timer_get_time() / 1000; }

// Claude's usage limits as last reported by the status line script. Index 0 is the
// 5-hour window, 1 the weekly one
struct Usage {
  int pct[2]{-1, -1};  // percent used; -1 = unknown, or the window has reset since
  char reset[2][16]{};  // reset time as text, formatted by the computer (the board has no clock)
  bool showing{false};  // the usage screen was asked for and its time is not up
};

// Holds an uploaded still image or animation in RAM and draws it on the display.
//   POST /liduska/image?fps=8&seconds=0&loop=1  body: N frames, 1 bit per pixel, row-major, MSB = leftmost
//   POST /liduska/clear
//   GET  /liduska/info                          limits and current state as JSON
// Also keeps the usage limits, as the board's one custom HTTP handler:
//   POST /liduska/usage?h5=62&h5s=5400&h5r=14:30&w=18&ws=300000&wr=po 9:00&show=10
//        percent, seconds until reset and reset time as text per window; every key is
//        optional, show = seconds to put the usage screen up
//   GET  /liduska/usage
class LiduskaImage : public Component, public AsyncWebHandler {
 public:
  explicit LiduskaImage(web_server_base::WebServerBase *base) : base_(base) {}
  void set_max_frames(uint16_t n) { this->max_frames_ = n; }
  void set_heap_reserve(uint32_t n) { this->heap_reserve_ = n; }
  void set_max_static_seconds(uint32_t n) { this->max_static_seconds_ = n; }

  void setup() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::WIFI - 1.0f; }

  bool canHandle(AsyncWebServerRequest *request) const override;
  void handleRequest(AsyncWebServerRequest *request) override;
  void handleBody(AsyncWebServerRequest *request, uint8_t *data, size_t len, size_t index, size_t total) override;
  bool isRequestHandlerTrivial() const override { return false; }

  // Draws the current frame; false when there is nothing to show
  bool draw(display::Display &it);
  void clear();
  bool active();
  uint64_t since();      // now_ms() of the last upload
  uint64_t last_post();  // now_ms() of the last request that changed what is on screen
  Usage usage();

 protected:
  size_t allowed_frames_() const;
  void send_info_(AsyncWebServerRequest *request);
  void handle_usage_(AsyncWebServerRequest *request, bool update);

  web_server_base::WebServerBase *base_;
  uint16_t max_frames_{48};
  uint32_t heap_reserve_{40000};
  uint32_t max_static_seconds_{600};

  std::mutex lock_;
  std::unique_ptr<uint8_t[]> frames_;
  uint16_t count_{0};
  uint8_t fps_{8};
  bool loop_{true};
  uint32_t seconds_{0};
  uint64_t since_{0};
  uint64_t last_post_{0};

  Usage usage_;
  uint64_t usage_reset_at_[2]{0, 0};  // now_ms() when each window resets
  uint64_t usage_show_until_{0};

  // Upload in progress; only touched from the web server task
  std::unique_ptr<uint8_t[]> pending_;
  size_t pending_size_{0};
  int upload_error_{0};
  const char *upload_error_msg_{""};
};

}  // namespace esphome::liduska_image
