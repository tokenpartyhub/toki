#pragma once
#include <SD_MMC.h>
#include "display.h"
#include "link.h"

namespace media {
constexpr size_t MAX_AUDIO = 16000 * 12, MAX_JPG = 480 * 1024;
uint16_t *thumbnail = nullptr;
uint8_t *frames = nullptr;
int16_t *pcm = nullptr;
size_t bytes = 0, samples = 0;
unsigned count = 0, elapsed = 0;
bool pending() { return bytes || samples; }
bool allocate() {
  if (!thumbnail)
    thumbnail = (uint16_t *)ps_malloc(224 * 168 * 2);
  if (!frames)
    frames = (uint8_t *)ps_malloc(MAX_JPG);
  if (!pcm)
    pcm = (int16_t *)ps_malloc(MAX_AUDIO * 2);
  return frames && pcm && thumbnail;
}
void clear() {
  if (thumbnail)
    memset(thumbnail, 0, 224 * 168 * 2);
  if (bytes)
    memset(frames, 0, bytes);
  if (samples)
    memset(pcm, 0, samples * 2);
  bytes = samples = count = elapsed = 0;
}
bool capture(bool clip) {
  clear();
  if (!allocate() || !hw::startCamera())
    return false;
  uint32_t t = millis();
  bool ok = true;
  for (int i = 0; i < (clip ? 12 : 1); i++) {
    while (millis() - t < unsigned(i * 250))
      delay(1);
    auto *fb = esp_camera_fb_get();
    if (!fb) {
      ok = false;
      break;
    }
    uint8_t *p = nullptr;
    size_t n = 0;
    ok = frame2jpg(fb, clip ? 65 : 85, &p, &n) && n && bytes + n + 4 <= MAX_JPG;
    if (ok) {
      // Every JPEG starts with an explicit little-endian length.
      uint32_t len = n;
      memcpy(frames + bytes, &len, 4);
      memcpy(frames + bytes + 4, p, n);
      bytes += 4 + n;
      count++;
      if (fb->width == 320 && fb->height == 240 && fb->len >= 320 * 240 * 2) {
        for (int y = 0; y < 168; y++)
          for (int x = 0; x < 224; x++) {
            int j = 2 * ((y * 240 / 168) * 320 + x * 320 / 224);
            thumbnail[y * 224 + x] = hw::pixels[(y + 54) * 240 + 8 + x] =
                fb->buf[j] * 256 + fb->buf[j + 1];
          }
        hw::flush();
      }
    }
    free(p);
    esp_camera_fb_return(fb);
    if (!ok)
      break;
    if (clip && i > 1 && hw::pressed())
      break;
  }
  elapsed = max(1UL, millis() - t);
  hw::stopCamera();
  if (!ok)
    clear();
  return ok;
}
bool record(unsigned seconds, bool holdButton, bool holdTouch) {
  samples = 0;
  if (!allocate() || !hw::startAudio(true)) {
    hw::stopAudio();
    return false;
  }
  unsigned t = millis(), last = t, failures = 0;
  while (samples < seconds * 16000 && millis() - t < seconds * 1000 + 500) {
    if (holdButton && !hw::pressed())
      break;
    if (holdTouch) {
      int x, y;
      if (!hw::touch(x, y)) {
        if (++failures >= 2)
          break;
      } else
        failures = 0;
    }
    if (!holdButton && !holdTouch && millis() - t > 400 && hw::pressed())
      break;
    size_t n = hw::readAudio(pcm + samples, seconds * 16000 - samples);
    samples += n;
    if (millis() - last > 160) {
      last = millis();
      int amp = 0;
      for (size_t i = samples - n; i < samples; i++)
        amp = max(amp, abs((int)pcm[i]));
      ui::rect(14, 174, 212, 12, ui::paper);
      ui::rect(14, 174, min(212, amp / 40), 12, ui::coral);
      ui::rect(14, 208, samples * 212 / (seconds * 16000), 4, ui::jade);
      hw::flush();
    }
  }
  hw::stopAudio();
  if (samples < 2400) {
    samples = 0;
    return false;
  }
  return true;
}
const char *kind() {
  return count > 1 ? "clip" : count ? (samples ? "question" : "photo") : "voice";
}
void send(bool serial, int id) {
  auto *j = linkio::event("capture", id);
  cJSON_AddStringToObject(j, "kind", kind());
  cJSON_AddNumberToObject(j, "frames", count);
  cJSON_AddNumberToObject(j, "elapsed", elapsed);
  cJSON_AddNumberToObject(j, "samples", samples);
  cJSON_AddNumberToObject(j, "size", bytes + samples * 2);
  uint32_t crc = bytes ? crc32_le(0, frames, bytes) : 0;
  if (samples)
    crc = crc32_le(crc, (uint8_t *)pcm, samples * 2);
  cJSON_AddNumberToObject(j, "crc", crc);
  Stream &stream = linkio::channel(serial);
  linkio::send(stream, j);
  for (int i = 0; i < 2; i++) {
    const uint8_t *p = i ? (uint8_t *)pcm : frames;
    size_t len = i ? samples * 2 : bytes;
    while (len) {
      size_t n = stream.write(p, min(len, (size_t)2048));
      if (!n)
        return;
      len -= n;
      p += n;
      delay(1);
    }
  }
}
bool save() {
  static bool mounted = false;
  if (!mounted) {
    SD_MMC.setPins(47, 48, 21);
    mounted = SD_MMC.begin("/sdcard", true, false, SDMMC_FREQ_DEFAULT);
  }
  if (!mounted)
    return false;
  char path[32];
  snprintf(path, sizeof(path), "/PO%08lX", (unsigned long)esp_random());
  if (SD_MMC.exists(path) || !SD_MMC.mkdir(path))
    return false;
  size_t p = 0;
  for (unsigned i = 0; i < count; i++) {
    uint32_t n;
    memcpy(&n, frames + p, 4);
    p += 4;
    String name = String(path) + "/" + String(i) + ".jpg";
    File f = SD_MMC.open(name, FILE_WRITE);
    if (!f || f.write(frames + p, n) != n)
      return false;
    p += n;
    f.close();
  }
  if (samples) {
    uint32_t n = samples * 2;
    uint32_t h[] = {0x46464952, n + 36, 0x45564157, 0x20746d66, 16, 0x10001,
                    16000,      32000,  0x100002,   0x61746164, n};
    File f = SD_MMC.open(String(path) + "/voice.wav", FILE_WRITE);
    if (!f || f.write((uint8_t *)h, sizeof(h)) != sizeof(h) || f.write((uint8_t *)pcm, n) != n)
      return false;
    f.close();
  }
  return true;
}
} // namespace media
