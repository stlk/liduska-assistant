#include "liduska_image.h"

#include <cstdlib>
#include <cstring>

#include <esp_heap_caps.h>

#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace esphome::liduska_image {

static const char *const TAG = "liduska_image";

void LiduskaImage::setup() {
  this->base_->init();
  this->base_->add_handler(this);
}

void LiduskaImage::dump_config() {
  ESP_LOGCONFIG(TAG,
                "Liduska assistant image:\n"
                "  Max frames: %u\n"
                "  Heap reserve: %u B\n"
                "  Frames allowed now: %u",
                this->max_frames_, (unsigned) this->heap_reserve_, (unsigned) this->allowed_frames_());
}

bool LiduskaImage::canHandle(AsyncWebServerRequest *request) const {
  char buf[AsyncWebServerRequest::URL_BUF_SIZE];
  StringRef url = request->url_to(buf);
  if (request->method() == HTTP_GET)
    return url == "/liduska/info" || url == "/liduska/usage";
  if (request->method() == HTTP_POST)
    return url == "/liduska/image" || url == "/liduska/clear" || url == "/liduska/usage";
  return false;
}

size_t LiduskaImage::allowed_frames_() const {
  // Old frames are freed before a new upload is stored, so their memory counts as available
  size_t largest = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT) + this->count_ * FRAME_BYTES;
  size_t by_heap = largest > this->heap_reserve_ ? (largest - this->heap_reserve_) / FRAME_BYTES : 0;
  return std::min<size_t>(this->max_frames_, by_heap);
}

void LiduskaImage::handleBody(AsyncWebServerRequest *request, uint8_t *data, size_t len, size_t index, size_t total) {
  char buf[AsyncWebServerRequest::URL_BUF_SIZE];
  if (request->url_to(buf) != "/liduska/image")
    return;
  if (index == 0) {
    this->pending_.reset();
    this->pending_size_ = 0;
    this->upload_error_ = 0;
    if (total == 0 || total % FRAME_BYTES != 0) {
      this->upload_error_ = 400;
      this->upload_error_msg_ = "body must be a whole number of 1024-byte frames (128x64, 1 bit per pixel)";
      return;
    }
    size_t frames = total / FRAME_BYTES;
    if (frames > this->allowed_frames_()) {
      this->upload_error_ = 422;  // the IDF server only sends 400, 401, 404, 409, 422 or 500
      this->upload_error_msg_ = "too many frames, see /liduska/info for allowed_frames";
      return;
    }
    // Free the old animation first so both never need to fit in RAM at once
    this->clear();
    this->pending_.reset(new (std::nothrow) uint8_t[total]);
    if (!this->pending_) {
      this->upload_error_ = 500;
      this->upload_error_msg_ = "not enough memory";
      return;
    }
    this->pending_size_ = total;
  }
  if (this->upload_error_ || !this->pending_ || index + len > this->pending_size_)
    return;
  memcpy(this->pending_.get() + index, data, len);
}

void LiduskaImage::send_info_(AsyncWebServerRequest *request) {
  char json[384];
  bool on = this->active();
  snprintf(json, sizeof(json),
           "{\"width\":%d,\"height\":%d,\"frame_bytes\":%u,\"max_fps\":%d,\"max_frames\":%u,"
           "\"allowed_frames\":%u,\"max_static_seconds\":%u,\"free_heap\":%u,\"largest_block\":%u,"
           "\"active\":%s,\"frames\":%u,\"fps\":%u,\"loop\":%s,\"seconds\":%u}",
           WIDTH, HEIGHT, (unsigned) FRAME_BYTES, MAX_FPS, this->max_frames_, (unsigned) this->allowed_frames_(),
           (unsigned) this->max_static_seconds_,
           (unsigned) heap_caps_get_free_size(MALLOC_CAP_8BIT),
           (unsigned) heap_caps_get_largest_free_block(MALLOC_CAP_8BIT), on ? "true" : "false",
           on ? this->count_ : 0, this->fps_, this->loop_ ? "true" : "false", (unsigned) this->seconds_);
  request->send(200, "application/json", json);
}

void LiduskaImage::handleRequest(AsyncWebServerRequest *request) {
  char buf[AsyncWebServerRequest::URL_BUF_SIZE];
  StringRef url = request->url_to(buf);

  if (url == "/liduska/info") {
    this->send_info_(request);
    return;
  }
  if (url == "/liduska/usage") {
    this->handle_usage_(request, request->method() == HTTP_POST);
    return;
  }
  if (url == "/liduska/clear") {
    this->clear();
    {
      std::lock_guard<std::mutex> guard(this->lock_);
      this->last_post_ = now_ms();
    }
    request->send(200, "application/json", "{\"ok\":true}");
    return;
  }

  // POST /liduska/image
  if (!this->upload_error_ && !this->pending_) {
    this->upload_error_ = 400;
    this->upload_error_msg_ = "send frames with Content-Type: application/octet-stream";
  }
  if (this->upload_error_) {
    char json[200];
    snprintf(json, sizeof(json), "{\"ok\":false,\"error\":\"%s\"}", this->upload_error_msg_);
    request->send(this->upload_error_, "application/json", json);
    ESP_LOGW(TAG, "Upload rejected: %s", this->upload_error_msg_);
    this->pending_.reset();
    this->upload_error_ = 0;
    return;
  }

  int fps = atoi(request->arg("fps").c_str());
  std::string loop = request->arg("loop");
  int seconds = atoi(request->arg("seconds").c_str());
  {
    std::lock_guard<std::mutex> guard(this->lock_);
    this->count_ = this->pending_size_ / FRAME_BYTES;
    this->frames_ = std::move(this->pending_);
    this->fps_ = fps > 0 ? std::min(fps, MAX_FPS) : 8;
    this->loop_ = loop.empty() || loop != "0";
    this->seconds_ = seconds > 0 ? seconds : 0;
    this->since_ = this->last_post_ = now_ms();
  }
  this->pending_size_ = 0;
  ESP_LOGI(TAG, "Showing %u frame(s) at %u fps", this->count_, this->fps_);
  this->send_info_(request);
}

void LiduskaImage::clear() {
  std::lock_guard<std::mutex> guard(this->lock_);
  this->frames_.reset();
  this->count_ = 0;
}

bool LiduskaImage::active() {
  std::lock_guard<std::mutex> guard(this->lock_);
  return this->frames_ != nullptr;
}

uint64_t LiduskaImage::since() {
  std::lock_guard<std::mutex> guard(this->lock_);
  return this->since_;
}

void LiduskaImage::handle_usage_(AsyncWebServerRequest *request, bool update) {
  static const char *const PCT[] = {"h5", "w"}, *const SECS[] = {"h5s", "ws"}, *const TEXT[] = {"h5r", "wr"};
  if (update) {
    std::lock_guard<std::mutex> guard(this->lock_);
    uint64_t now = now_ms();
    for (int i = 0; i < 2; i++) {
      std::string pct = request->arg(PCT[i]), secs = request->arg(SECS[i]), text = request->arg(TEXT[i]);
      if (!pct.empty())
        this->usage_.pct[i] = std::max(0, atoi(pct.c_str()));
      if (!secs.empty())
        this->usage_reset_at_[i] = now + (uint64_t) std::max(0L, atol(secs.c_str())) * 1000;
      if (!text.empty())
        snprintf(this->usage_.reset[i], sizeof(this->usage_.reset[i]), "%s", text.c_str());
    }
    int show = atoi(request->arg("show").c_str());
    if (show > 0) {
      this->usage_show_until_ = now + (uint64_t) std::min(show, 60) * 1000;
      this->last_post_ = now;  // wakes the display from away mode
    } else if (request->arg("show") == "0") {
      this->usage_show_until_ = 0;
    }
  }
  Usage u = this->usage();
  char json[200];
  snprintf(json, sizeof(json),
           "{\"h5\":%d,\"h5r\":\"%s\",\"w\":%d,\"wr\":\"%s\",\"showing\":%s}", u.pct[0], u.reset[0],
           u.pct[1], u.reset[1], u.showing ? "true" : "false");
  request->send(200, "application/json", json);
}

Usage LiduskaImage::usage() {
  std::lock_guard<std::mutex> guard(this->lock_);
  uint64_t now = now_ms();
  for (int i = 0; i < 2; i++) {
    // The window has reset, so the old number means nothing any more
    if (this->usage_.pct[i] >= 0 && this->usage_reset_at_[i] && now >= this->usage_reset_at_[i]) {
      this->usage_.pct[i] = -1;
      this->usage_.reset[i][0] = 0;
    }
  }
  Usage u = this->usage_;
  u.showing = now < this->usage_show_until_;
  return u;
}

uint64_t LiduskaImage::last_post() {
  std::lock_guard<std::mutex> guard(this->lock_);
  return this->last_post_;
}

bool LiduskaImage::draw(display::Display &it) {
  std::lock_guard<std::mutex> guard(this->lock_);
  if (!this->frames_)
    return false;
  uint64_t elapsed = now_ms() - this->since_;
  uint64_t limit = (uint64_t) this->seconds_ * 1000;  // 0 = none
  if (this->max_static_seconds_ && (this->count_ == 1 || !this->loop_)) {
    // A frame that stands still is capped, counted from when a play-once animation ends
    uint64_t cap = (uint64_t) this->max_static_seconds_ * 1000 + (uint64_t) (this->count_ - 1) * 1000 / this->fps_;
    if (limit == 0 || cap < limit)
      limit = cap;
  }
  if (limit && elapsed >= limit) {
    // Expired: give the memory back
    this->frames_.reset();
    this->count_ = 0;
    return false;
  }
  // 64-bit: at 30 fps a 32-bit product overflows after 40 hours
  uint64_t idx = elapsed * this->fps_ / 1000;
  idx = this->loop_ ? idx % this->count_ : std::min<uint64_t>(idx, this->count_ - 1);
  const uint8_t *frame = this->frames_.get() + idx * FRAME_BYTES;
  for (int y = 0; y < HEIGHT; y++) {
    for (int xb = 0; xb < WIDTH / 8; xb++) {
      uint8_t b = frame[y * (WIDTH / 8) + xb];
      if (b == 0)
        continue;
      for (int bit = 0; bit < 8; bit++) {
        if (b & (0x80 >> bit))
          it.draw_pixel_at(xb * 8 + bit, y, display::COLOR_ON);
      }
    }
  }
  return true;
}

}  // namespace esphome::liduska_image
