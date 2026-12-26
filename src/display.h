#pragma once
#ifndef UI_SIM
#include "board.h"
#endif
#include "font_data.h"
namespace ui {
using hw::pixels;
constexpr uint16_t bg = 0x08e5, paper = 0x11a8, white = 0xffff, jade = 0x76bd, muted = 0x9d98,
                   ink = 0x0904, gold = 0xfe0b, coral = 0xfb8e;
void rect(int x, int y, int w, int h, uint16_t c) {
  for (int j = max(0, y); j < min(320, y + h); j++)
    if (x < 240 && x + w > 0)
      std::fill(pixels + j * 240 + max(x, 0), pixels + j * 240 + min(x + w, 240), c);
}
void disc(int x, int y, int r, uint16_t c) {
  for (int j = -r; j <= r; j++) {
    int a = sqrtf(r * r - j * j);
    rect(x - a, y + j, 2 * a + 1, 1, c);
  }
}
void box(int x, int y, int w, int h, int r, uint16_t c) {
  rect(x + r, y, w - 2 * r, h, c);
  rect(x, y + r, w, h - 2 * r, c);
  for (int i : {x + r, x + w - r - 1})
    for (int j : {y + r, y + h - r - 1})
      disc(i, j, r, c);
}
uint32_t next(const char *&s) {
  uint8_t b = *s++;
  if (b < 128)
    return b;
  int n = b < 192 ? 0 : b < 224 ? 1 : b < 240 ? 2 : 3;
  uint32_t c = b & ((1 << (6 - n)) - 1);
  if (!n)
    return '?';
  while (n--) {
    if ((*s & 0xc0) != 0x80)
      return '?';
    c = c * 64 + (*s++ & 63);
  }
  return c;
}
bool visible(const char *s) {
  while (*s) {
    uint32_t c = next(s);
    if (c < 32 || !std::binary_search(glyphID, glyphID + sizeof(glyphID) / sizeof(*glyphID), c))
      return false;
  }
  return true;
}
int advance(uint32_t c) { return c < 128 ? 10 : 17; }
int width(const char *s) {
  int w = 0;
  while (*s)
    w += advance(next(s));
  return w;
}
uint16_t blend(uint16_t c, uint16_t b, int q) {
  if (q == 3)
    return c;
  int p = 3 - q;
  return (((c >> 11) * q + (b >> 11) * p) / 3 << 11) |
         ((((c >> 5 & 63) * q + (b >> 5 & 63) * p) / 3) << 5) | ((c & 31) * q + (b & 31) * p) / 3;
}
void draw(int x, int y, uint32_t c, uint16_t color, int scale) {
  if (c == 32)
    return;
  auto last = glyphID + sizeof(glyphID) / sizeof(*glyphID);
  auto m = std::lower_bound(glyphID, last, c);
  if (m == last || *m != c)
    m = glyphID + 31;
  const auto *mask = glyph[m - glyphID];
  if (c < 128)
    x -= 3 * scale;
  for (int i = 0; i < 256; i++) {
    int a = mask[i / 4] >> (6 - 2 * (i % 4)) & 3;
    int X = x + i % 16 * scale, Y = y + i / 16 * scale;
    if (a && X >= 0 && X < 240 && Y >= 0 && Y < 320)
      rect(X, Y, scale, scale, blend(color, pixels[Y * 240 + X], a));
  }
}
const char *text(int x, int y, const char *s, uint16_t color = white, int scale = 1, int lines = 1,
                 int end = 233) {
  int start = x;
  while (*s) {
    const char *p = s;
    uint32_t c = next(s);
    int w = advance(c) * scale;
    if (c == '\n' || x + w > end) {
      if (--lines <= 0)
        return c == '\n' ? s : p;
      y += scale * 16 + 6;
      x = start;
      if (c == '\n')
        continue;
    }
    draw(x, y, c, color, scale);
    x += w;
  }
  return s;
}
void center(int y, const char *s, uint16_t c = white, int scale = 1) {
  text(max(4, (240 - width(s) * scale) / 2), y, s, c, scale);
}
void tile(int x, int y, int w, int h, const char *label, uint16_t color = paper,
          uint16_t fg = white) {
  box(x, y, w, h, 12, color);
  text(x + (w - width(label)) / 2, y + (h - 16) / 2, label, fg);
}
void meter(int y, uint16_t c, int phase) {
  for (int i = -12; i <= 12; i++) {
    int radius = 2 + abs(sinf(i * .84f + phase * .32f)) * (32 - abs(i) * 2.6f);
    box(118 + i * 7, y - radius, 4, radius * 2, 2, c);
  }
}
void start(const char *link, bool locked) {
  rect(0, 0, 240, 320, bg);
  disc(16, 19, 4, locked ? coral : jade);
  text(27, 11, locked ? "隐私锁" : "TOKI", locked ? coral : white);
  text(227 - width(link), 11, link, muted);
}
void home(bool locked, const char *clock, const char *sub, uint8_t waiting = 0) {
  center(49, clock, white, 2);
  if (waiting && !locked) {
    char label[28];
    if (waiting > 99)
      snprintf(label, sizeof(label), "99+ 个问题");
    else
      snprintf(label, sizeof(label), "%u 个问题", unsigned(waiting));
    box(12, 92, 216, 64, 14, paper);
    center(108, label, gold, 2);
    center(168, "去 Pebble 或 T3 回答", white);
  } else {
    meter(124, locked ? muted : jade, 0);
    center(168, sub, muted);
  }
  tile(10, 198, 105, 46, "拍照", paper);
  tile(124, 198, 106, 46, "短片");
  tile(10, 253, 105, 51, "工具");
  tile(124, 253, 106, 51, "按住说话", locked ? muted : jade, ink);
}
void recording(bool remote) {
  center(83, "录音中", coral, 2);
  center(137, remote ? "短按侧键停止" : "松开结束");
  rect(14, 174, 212, 12, paper);
  rect(14, 208, 212, 4, paper);
}
void end() { hw::flush(); }
} // namespace ui
