#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <Preferences.h>
#include <cJSON.h>
#include <esp32s3/rom/crc.h>
#include "board.h"
#include "reminders.h"

const char *field(cJSON *j, const char *key) {
  cJSON *v = cJSON_GetObjectItemCaseSensitive(j, key);
  return cJSON_IsString(v) ? v->valuestring : "";
}
double number(cJSON *j, const char *key) {
  cJSON *v = cJSON_GetObjectItemCaseSensitive(j, key);
  return cJSON_IsNumber(v) ? v->valuedouble : 0;
}
Preferences prefs;
namespace linkio {
WiFiClientSecure tls;
String host, token, ca;
uint32_t usbAt = 0, wifiAt = 0, lastTry = 0;
uint16_t port;
bool usb() { return usbAt && millis() - usbAt < 18000; }
bool online() { return usb() || (wifiAt && millis() - wifiAt < 18000 && tls.connected()); }
const char *name() { return usb() ? "USB" : online() ? "Wi-Fi" : "离线"; }
Stream &channel(bool serial) { return serial ? (Stream &)Serial : (Stream &)tls; }
void send(Stream &io, cJSON *j, const uint8_t *data = nullptr, size_t len = 0) {
  if (len) {
    cJSON_AddNumberToObject(j, "size", len);
    cJSON_AddNumberToObject(j, "crc", crc32_le(0, data, len));
  }
  char *s = cJSON_PrintUnformatted(j);
  if (s) {
    io.print("PO1 ");
    io.print(s);
    io.print('\n');
    free(s);
    for (size_t i = 0; i < len;) {
      size_t n = io.write(data + i, min((size_t)2048, len - i));
      if (!n)
        break;
      i += n;
      delay(1);
    }
  }
  cJSON_Delete(j);
}
cJSON *event(const char *type, int id = 0) {
  auto *j = cJSON_CreateObject();
  cJSON_AddStringToObject(j, "event", type);
  cJSON_AddNumberToObject(j, "id", id);
  return j;
}
void result(bool serial, int id, const char *state) {
  auto *j = event("result", id);
  cJSON_AddStringToObject(j, "state", state);
  send(channel(serial), j);
}
void status(bool serial, bool locked, bool busy, int id, const char *page, bool dark,
            const Reminders &reminders, bool focus) {
  auto *j = event("status", id);
  cJSON_AddStringToObject(j, "device", "TOKI-S3");
  cJSON_AddStringToObject(j, "fw", "toki-0.3");
  cJSON_AddNumberToObject(j, "uptime", millis() / 1000);
  cJSON_AddNumberToObject(j, "ram", ESP.getFreePsram());
  cJSON_AddNumberToObject(j, "camera_pid", hw::cameraPID);
  cJSON_AddBoolToObject(j, "panel", hw::panel);
  cJSON_AddBoolToObject(j, "touch", hw::touchOK);
  cJSON_AddBoolToObject(j, "pca9557", hw::expanderPresent);
  cJSON_AddBoolToObject(j, "es7210", hw::adcPresent);
  cJSON_AddBoolToObject(j, "es8311", hw::dacPresent);
  cJSON_AddStringToObject(j, "page", page);
  cJSON_AddBoolToObject(j, "dark", dark);
  cJSON_AddBoolToObject(j, "focus", focus);
  cJSON_AddNumberToObject(j, "waiting", reminders.waiting);
  cJSON_AddNumberToObject(j, "alert_shown", reminders.shown);
  cJSON_AddNumberToObject(j, "alerts", reminders.alerts);
  cJSON_AddBoolToObject(j, "flipped", hw::flipped);
  cJSON_AddNumberToObject(j, "lcd_writes", hw::framesSent);
  cJSON_AddNumberToObject(j, "spi_mode", hw::lcdMode);
  cJSON_AddNumberToObject(j, "cs_errors", hw::csErrors);
  cJSON_AddNumberToObject(j, "touches", hw::touches);
  cJSON_AddNumberToObject(j, "keys", hw::keys);
  cJSON_AddNumberToObject(j, "playbacks", hw::playbacks);
  cJSON_AddBoolToObject(j, "locked", locked);
  cJSON_AddBoolToObject(j, "busy", busy);
  cJSON_AddBoolToObject(j, "wifi_configured", host.length() > 0);
  cJSON_AddBoolToObject(j, "wifi_joined", WiFi.status() == WL_CONNECTED);
  send(channel(serial), j);
}
void network() {
  host = prefs.getString("host");
  if (!host.length())
    return;
  token = prefs.getString("token");
  port = prefs.getUShort("port");
  ca = prefs.getString("ca");
  if (!ca.length() || !port || token.length() != 64) {
    host = "";
    return;
  }
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(prefs.getString("ssid").c_str(), prefs.getString("pw").c_str());
  tls.setCACert(ca.c_str());
  tls.setHandshakeTimeout(5);
}
bool pair(cJSON *j) {
  const char *ssid = field(j, "ssid"), *pw = field(j, "password"), *h = field(j, "host"),
             *key = field(j, "token"), *cert = field(j, "ca");
  int p = number(j, "port");
  if (!*ssid || strlen(ssid) > 32 || strlen(pw) > 63 || strlen(key) != 64 || !*h ||
      strlen(h) > 200 || p < 1 || p > 65535 || strncmp(cert, "-----BEGIN CERTIFICATE-----", 27))
    return false;
  prefs.remove("host");
  return prefs.putString("ssid", ssid) && prefs.putString("pw", pw) &&
         prefs.putString("token", key) && prefs.putString("ca", cert) &&
         prefs.putUShort("port", p) && prefs.putString("host", h);
}
void connect(bool free) {
  if (usb()) {
    if (tls.connected())
      tls.stop();
    wifiAt = 0;
    return;
  }
  if (!free || !host.length() || WiFi.status() != WL_CONNECTED)
    return;
  if (tls.connected() && millis() - wifiAt < 18000)
    return;
  if (lastTry && millis() - lastTry < 25000)
    return;
  lastTry = millis();
  wifiAt = 0;
  tls.stop();
  if (tls.connect(host.c_str(), port, 2000)) {
    auto *j = event("auth");
    cJSON_AddStringToObject(j, "token", token.c_str());
    send(tls, j);
    // Ready only after an authenticated host sends its first ping.
  }
}
struct Decoder {
  char line[3600];
  int used = 0;
  bool drop = false;
  cJSON *poll(Stream &io) {
    while (io.available()) {
      int b = io.read();
      if (b < 0)
        break;
      if (b == '\n') {
        line[used] = 0;
        used = 0;
        bool valid = !drop && !strncmp(line, "PO1 ", 4);
        drop = false;
        if (valid)
          return cJSON_Parse(line + 4);
      } else if (!b || used >= int(sizeof(line)) - 1)
        drop = true;
      else
        line[used++] = b;
    }
    return nullptr;
  }
} uart, lan;
} // namespace linkio
