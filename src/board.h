#pragma once
#include <Arduino.h>
#include <Wire.h>
#include <SPI.h>
#include <driver/i2s.h>
#include <esp_camera.h>
#include "vendor/es7210.h"
#include "vendor/es8311.h"

// Toki ESP32-S3 N16R8 pin map. All I2C users share bus 0.
namespace hw {
constexpr int W = 240, H = 320, DC = 39, KEY = 0;
// Normally open dome on GPIO10 to GND, fitted only with the R4 flex.
constexpr int THUMB = 10;
bool pressed() { return digitalRead(KEY) == LOW || digitalRead(THUMB) == LOW; }
constexpr auto AUDIO = I2S_NUM_1;
SPIClass lcd(HSPI);
uint16_t *pixels;
bool panel = false, touchOK = false, mic = false, speaker = false, io = false, flipped = false;
bool adcPresent = false, dacPresent = false, expanderPresent = false;
uint32_t touches = 0, keys = 0, playbacks = 0, framesSent = 0;
uint8_t output = 5; // LCD deselected, PA off, camera powered down
uint8_t lcdMode = SPI_MODE2;
constexpr int BRIGHT = 210;
uint32_t csErrors = 0;
bool probe(int a) {
  Wire.beginTransmission(a);
  return Wire.endTransmission() == 0;
}
bool reg(int a, int r, int v) {
  Wire.beginTransmission(a);
  Wire.write(r);
  Wire.write(v);
  return Wire.endTransmission() == 0;
}
bool expander(uint8_t mask, bool on) {
  uint8_t b = on ? output | mask : output & ~mask;
  if (!io || !reg(0x19, 1, b))
    return false;
  output = b;
  return true;
}
// Toki uses a low-side control signal: IO42 low lights the panel.
void light(int level) { ledcWrite(6, 255 - level); }
void selectLCD(bool active) {
  if (!expander(1, !active))
    ++csErrors;
}
void command(uint8_t op, const uint8_t *data = nullptr, int n = 0) {
  digitalWrite(DC, LOW);
  selectLCD(true);
  lcd.write(op);
  digitalWrite(DC, HIGH);
  if (n)
    lcd.writeBytes(data, n);
  if (op != 0x2c) // RAMWR stays selected until the last pixel.
    selectLCD(false);
}
void orient(bool rotate) {
  flipped = rotate;
  uint8_t mode = rotate ? 0xc0 : 0x00;
  if (panel)
    command(0x36, &mode, 1);
}
void flush() {
  if (!panel)
    return;
  uint8_t xx[] = {0, 0, 0, 239}, yy[] = {0, 0, 1, 63};
  command(0x2a, xx, 4);
  command(0x2b, yy, 4);
  command(0x2c);
  // writePixels swaps the two bytes of each RGB565 sample.
  for (int y = 0; y < H; y += 8)
    lcd.writePixels(pixels + y * W, W * 8 * 2);
  selectLCD(false);
  ++framesSent;
}
void initLCD(uint8_t mode) {
  // Set the idle clock level with CS high. Generate a new CS edge after reset.
  light(0);
  selectLCD(false);
  if (panel)
    lcd.endTransaction();
  lcdMode = mode;
  lcd.beginTransaction(SPISettings(20000000, MSBFIRST, mode));
  delay(20);
  command(0x01);
  delay(150);
  command(0x11);
  delay(125);
  uint8_t fmt = 0x55;
  command(0x3a, &fmt, 1);
  command(0x21);
  command(0x13);
  panel = true;
  orient(flipped);
  flush();
  command(0x29);
  delay(25);
  light(BRIGHT);
}
bool touch(int &x, int &y) {
  if (!touchOK)
    return false;
  Wire.beginTransmission(0x38);
  Wire.write(2);
  if (Wire.endTransmission(false) || Wire.requestFrom(0x38, 5) != 5)
    return false;
  int count = Wire.read() & 15;
  x = (Wire.read() & 15) << 8;
  x |= Wire.read();
  y = (Wire.read() & 15) << 8;
  y |= Wire.read();
  if (count != 1 || x >= W || y >= H)
    return false;
  if (flipped) {
    x = W - 1 - x;
    y = H - 1 - y;
  }
  return true;
}
void begin() {
  pinMode(KEY, INPUT_PULLUP);
  pinMode(THUMB, INPUT_PULLUP);
  if (!Wire.begin(1, 2, 100000))
    return;
  Wire.setTimeOut(25);
  touchOK = probe(0x38);
  adcPresent = probe(0x41);
  dacPresent = probe(0x18);
  expanderPresent = probe(0x19);
  // Avoid driving an unrelated panel if this is not the expected board.
  if (!expanderPresent || !(touchOK || adcPresent) || !dacPresent)
    return;
  io = reg(0x19, 1, output) && reg(0x19, 3, 0xf8);
  if (!io)
    return;
  pixels = (uint16_t *)ps_calloc(W * H, 2);
  if (!pixels)
    return;
  ledcSetup(6, 5000, 8);
  ledcAttachPin(42, 6);
  light(0);
  pinMode(DC, OUTPUT);
  digitalWrite(DC, HIGH);
  lcd.begin(41, -1, 40, -1);
  initLCD(lcdMode);
}
bool audioBus = false;
bool startAudio(bool input) {
  if (!panel)
    return false;
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | (input ? I2S_MODE_RX : I2S_MODE_TX));
  cfg.sample_rate = 16000;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
  cfg.dma_buf_count = 8;
  cfg.dma_buf_len = 256;
  cfg.tx_desc_auto_clear = true;
  cfg.mclk_multiple = I2S_MCLK_MULTIPLE_256;
  i2s_pin_config_t pins = {};
  pins.mck_io_num = 38;
  pins.bck_io_num = 14;
  pins.ws_io_num = 13;
  pins.data_out_num = input ? -1 : 45;
  pins.data_in_num = input ? 12 : -1;
  if (i2s_driver_install(AUDIO, &cfg, 0, nullptr) != ESP_OK)
    return false;
  audioBus = true;
  if (i2s_set_pin(AUDIO, &pins) != ESP_OK)
    return false;
  if (input) {
    es7210_dev_handle_t h = nullptr;
    es7210_i2c_config_t bus = {I2C_NUM_0, 0x41};
    es7210_codec_config_t adc = {16000,
                                 256,
                                 ES7210_I2S_FMT_I2S,
                                 ES7210_I2S_BITS_16B,
                                 ES7210_MIC_BIAS_2V87,
                                 ES7210_MIC_GAIN_24DB,
                                 {0}};
    if (es7210_new_codec(&bus, &h) != ESP_OK)
      return false;
    mic = es7210_config_codec(h, &adc) == ESP_OK && es7210_config_volume(h, 0) == ESP_OK;
    es7210_del_codec(h);
    return mic;
  }
  es8311_handle_t dac = es8311_create(I2C_NUM_0, ES8311_ADDRRES_0);
  if (!dac)
    return false;
  es8311_clock_config_t clk = {false, false, true, 4096000, 16000};
  speaker = es8311_init(dac, &clk, ES8311_RESOLUTION_16, ES8311_RESOLUTION_16) == ESP_OK &&
            es8311_voice_volume_set(dac, 50, nullptr) == ESP_OK && expander(2, true);
  es8311_delete(dac);
  return speaker;
}
void stopAudio() {
  if (output & 2)
    expander(2, false);
  if (audioBus) {
    i2s_driver_uninstall(AUDIO);
    audioBus = false;
  }
}
size_t readAudio(int16_t *dst, size_t cap) {
  int16_t buf[1024];
  size_t n = 0;
  if (i2s_read(AUDIO, buf, min(cap, (size_t)512) * 4, &n, pdMS_TO_TICKS(42)) != ESP_OK)
    return 0;
  for (size_t i = 0; i < n / 4; i++)
    dst[i] = buf[2 * i];
  return n / 4;
}
bool play(const int16_t *src, size_t samples) {
  bool ok = startAudio(false);
  while (ok && samples) {
    int16_t buf[512];
    size_t n = min(samples, (size_t)256), w = 0;
    for (size_t i = 0; i < n; i++)
      buf[2 * i] = buf[2 * i + 1] = src[i];
    ok = i2s_write(AUDIO, buf, n * 4, &w, pdMS_TO_TICKS(200)) == ESP_OK && w == n * 4;
    src += n;
    samples -= n;
    if (pressed())
      break;
  }
  if (ok) {
    delay(135);
    ++playbacks;
  }
  stopAudio();
  return ok;
}
int cameraPID = 0;
bool startCamera() {
  if (!panel || !expander(4, false))
    return false;
  delay(30);
  camera_config_t a = {};
  a.ledc_channel = LEDC_CHANNEL_1;
  a.ledc_timer = LEDC_TIMER_0;
  a.pin_d0 = 16;
  a.pin_d1 = 18;
  a.pin_d2 = 8;
  a.pin_d3 = 17;
  a.pin_d4 = 15;
  a.pin_d5 = 6;
  a.pin_d6 = 4;
  a.pin_d7 = 9;
  a.pin_xclk = 5;
  a.pin_pclk = 7;
  a.pin_vsync = 3;
  a.pin_href = 46;
  a.pin_sccb_sda = -1;
  a.pin_sccb_scl = 2;
  a.sccb_i2c_port = 0;
  a.pin_pwdn = -1;
  a.pin_reset = -1;
  a.xclk_freq_hz = 24000000;
  a.pixel_format = PIXFORMAT_RGB565;
  a.frame_size = FRAMESIZE_QVGA;
  a.jpeg_quality = 12;
  a.fb_count = 2;
  a.fb_location = CAMERA_FB_IN_PSRAM;
  a.grab_mode = CAMERA_GRAB_LATEST;
  if (esp_camera_init(&a) != ESP_OK) {
    expander(4, true);
    return false;
  }
  auto *s = esp_camera_sensor_get();
  if (s)
    cameraPID = s->id.PID;
  delay(400);
  return true;
}
void stopCamera() {
  esp_camera_deinit();
  expander(4, true);
}
} // namespace hw
