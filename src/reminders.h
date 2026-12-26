#pragma once
#include <stdint.h>

// Counts expire even if the Mac disappears. A new batch is acknowledged only
// after the home screen rendered it. Never turn a reminder into a button press.
struct Reminders {
  uint8_t waiting = 0;
  uint32_t refreshed = 0, shown = 0, alerts = 0;
  static constexpr uint32_t lifetime = 16000, lightMs = 12000;

  void update(uint32_t now, int count, bool available) {
    refreshed = now;
    waiting = available && count > 0 && count <= 100 ? count : 0;
  }

  bool needsLight(uint32_t receipt) const {
    return waiting && receipt && receipt != shown;
  }

  void displayed(uint32_t receipt) {
    shown = receipt;
    ++alerts;
  }

  void expire(uint32_t now) {
    if (now - refreshed >= lifetime)
      waiting = 0;
  }
};
