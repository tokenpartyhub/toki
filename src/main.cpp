#include "media.h"
#include <sys/time.h>
using namespace ui;
namespace net = linkio;
enum Page { HOME, TOOLS, PREVIEW, CARD, ASK, WAIT };
Page page = HOME;
Reminders reminders;
constexpr uint32_t sleepMs = 65000;
constexpr const char *pageNames[] = {"home", "tools", "preview", "card", "ask", "wait"};
cJSON *pairProposal = nullptr;
bool locked = false, dark = false, dirty = true, key = false, finger = false, suppress = false;
bool peerSerial = true;
String pending, title, body, lastTitle, lastBody;
uint32_t deadline = 0, focusUntil = 0, activity = 0, keyFrom = 0, rendered = 0, readUntil = 0;
bool testingScreen = false;
int request = 0, seconds = 4;
size_t offset = 0, nextOffset = 0;
bool due(uint32_t t) { return t && int32_t(millis() - t) >= 0; }
bool idle() { return page == HOME || page == CARD || page == TOOLS; }
void change(Page p) {
  testingScreen = false;
  page = p;
  reminders.waiting = 0;
  dirty = true;
  activity = millis();
  dark = false;
  if (hw::panel)
    hw::light(hw::BRIGHT);
}
void notice(const char *t, const char *s) {
  title = t;
  body = s;
  offset = 0;
  change(CARD);
}
void wake() {
  if (hw::panel)
    hw::light(hw::BRIGHT);
  dark = false;
  dirty = true;
  activity = millis();
}
void message(const char *label, const char *hint, uint16_t c = jade) {
  start(net::name(), locked);
  center(83, label, c, 2);
  center(137, hint);
  end();
}
void paint() {
  if (!hw::panel || dark)
    return;
  start(net::name(), locked);
  if (page == HOME) {
    char display[20];
    time_t now = time(nullptr);
    struct tm t = {};
    if (focusUntil) {
      int n = max(0, int(focusUntil - millis()) / 1000);
      snprintf(display, sizeof(display), "%02d:%02d", n / 60, n % 60);
    } else if (now > 1700000000) {
      localtime_r(&now, &t);
      strftime(display, sizeof(display), "%H:%M", &t);
    } else
      strcpy(display, "Toki");
    home(locked, display,
         locked       ? "工具中可解除隐私锁"
         : focusUntil ? "专注计时中"
                      : "按住侧键也能说话",
         reminders.waiting);
  } else if (page == TOOLS) {
    center(45, "随身工具");
    tile(10, 80, 105, 45, locked ? "解除锁定" : "隐私锁", locked ? coral : paper,
         locked ? ink : white);
    tile(125, 80, 105, 45, "上条回复");
    tile(10, 137, 105, 45, focusUntil ? "停止计时" : "专注 25 分");
    tile(125, 137, 105, 45, "翻转屏幕");
    tile(10, 194, 105, 45, "设备状态");
    tile(125, 194, 105, 45, "断开配对");
    tile(10, 255, 220, 46, "返回", jade, ink);
  } else if (page == PREVIEW) {
    if (media::count) {
      for (int y = 0; y < 144; y++)
        for (int x = 0; x < 192; x++)
          hw::pixels[(y + 32) * 240 + 24 + x] =
              media::thumbnail[y * 168 / 144 * 224 + x * 224 / 192];
      center(183,
             media::count > 1 ? "短片末帧"
             : media::samples ? "照片和语音"
                              : "按住侧键补充问题",
             gold);
    } else {
      center(56, "语音", white, 2);
      char info[40];
      snprintf(info, sizeof(info), "%.1f 秒语音", media::samples / 16000.0);
      center(111, info, muted);
      center(150, "尚未发送", gold);
    }
    tile(10, 208, 102, 43, "丢弃");
    tile(122, 208, 108, 43, "存到 TF");
    tile(10, 259, 220, 48, net::online() ? "发送给助手" : "等待连接", net::online() ? jade : muted,
         ink);
  } else if (page == ASK) {
    center(43,
           pending == "unpair"    ? "解除配对"
           : pending == "confirm" ? "请你确认"
                                  : "设备调用请求",
           gold);
    text(12, 82, body.c_str(), white, 1, 6, 232);
    center(223, "短按实体键确认", gold);
    tile(10, 260, 220, 46, "拒绝");
  } else if (page == WAIT) {
    center(125, "已传输", white, 2);
    center(188, "等待主机回执", muted);
  } else {
    text(12, 44, title.c_str(), jade);
    const char *startAt = body.c_str() + offset;
    nextOffset = text(12, 80, startAt, white, 1, 7, 232) - body.c_str();
    if (testingScreen) {
      rect(12, 150, 72, 54, 0xf800);
      rect(84, 150, 72, 54, 0x07e0);
      rect(156, 150, 72, 54, 0x001f);
      center(216, "红      绿      蓝");
    }
    tile(10, 253, 65, 50, "主页");
    tile(83, 253, 72, 50, "朗读");
    tile(163, 253, 67, 50, nextOffset < body.length() ? "下页" : "首屏");
  }
  end();
  rendered = millis();
  dirty = false;
}
void transmit(bool local) {
  if (!net::online())
    return;
  if (local) {
    peerSerial = net::usb();
    request = 0;
  }
  message("传输中", "请保持连接");
  media::send(peerSerial, request);
  change(WAIT);
  deadline = millis() + 10000;
}
void take(const String &action, bool remote, bool touch = false) {
  if (locked) {
    notice("隐私锁", "请在工具中解除锁定");
    return;
  }
  bool audio = action == "voice";
  if (audio) {
    start(net::name(), false);
    recording(remote);
    end();
  } else
    message(action == "clip" ? "录像中" : "拍照中", "镜头已启用", coral);
  bool ok = audio ? media::record(remote ? seconds : 12, !remote && !touch, touch)
                  : media::capture(action == "clip");
  suppress = true;
  if (!ok) {
    if (remote)
      net::result(peerSerial, request, "sensor_error");
    if (media::pending())
      change(PREVIEW);
    else
      notice("未能采集", audio ? "请重试，按住稍久一些。" : "相机初始化或取帧失败。");
  } else if (remote) {
    if (net::online() && net::usb() == peerSerial)
      transmit(false);
    else {
      media::clear();
      notice("连接中断", "本次采集已丢弃。");
    }
  } else
    change(PREVIEW);
}
void answer(bool yes) {
  if (pending == "pair") {
    bool ok = yes && pairProposal && net::pair(pairProposal);
    cJSON_Delete(pairProposal);
    pairProposal = nullptr;
    net::result(true, request, ok ? "paired" : yes ? "invalid" : "declined");
    if (ok) {
      Serial.flush();
      delay(200);
      ESP.restart();
    }
    change(HOME);
    return;
  }
  if (pending == "unpair") {
    if (yes) {
      for (auto k : {"host", "port", "token", "ca", "ssid", "pw"})
        prefs.remove(k);
      WiFi.disconnect(true, true);
      ESP.restart();
    }
    change(HOME);
    return;
  }
  if (!net::online() || peerSerial != net::usb()) {
    change(HOME);
    return;
  }
  if (yes && pending != "confirm")
    take(pending, true);
  else {
    net::result(peerSerial, request, yes ? "approved" : "declined");
    change(HOME);
  }
}
void timer(int sec) {
  focusUntil = sec ? millis() + sec * 1000 : 0;
  change(HOME);
}
void touchDown(int x, int y) {
  if (page == HOME) {
    if (y >= 198 && y < 244)
      take(x < 120 ? "photo" : "clip", false);
    else if (y >= 253) {
      if (x < 120)
        change(TOOLS);
      else
        take("voice", false, true);
    }
  } else if (page == TOOLS) {
    if (y >= 255)
      change(HOME);
    else if (y >= 194 && y <= 239) {
      if (x >= 120) {
        pending = "unpair";
        body = "清除本机保存的无线网络和主机配对。";
        deadline = millis() + 15000;
        change(ASK);
      } else {
        char s[200];
        snprintf(s, sizeof(s), "%s\n触摸 %s\n相机 ID %04X\n可用内存 %u KB\n未采集时相机关闭",
                 net::name(), hw::touchOK ? "在线" : "未检出", hw::cameraPID,
                 ESP.getFreePsram() / 1024);
        notice("Toki 0.3", s);
      }
    } else if (y >= 137 && y <= 182) {
      if (x < 120)
        timer(focusUntil ? 0 : 1500);
      else {
        hw::orient(!hw::flipped);
        prefs.putBool("flip", hw::flipped);
        change(HOME);
      }
    } else if (y >= 80 && y <= 125) {
      if (x < 120) {
        locked = !locked;
        prefs.putBool("lock", locked);
        change(HOME);
      } else if (lastBody.length())
        notice(lastTitle.c_str(), lastBody.c_str());
      else
        notice("收件箱", "还没有收到回复。");
    }
  } else if (page == CARD && y >= 250) {
    if (x < 79)
      change(HOME);
    else if (x > 158) {
      offset = nextOffset < body.length() ? nextOffset : 0;
      dirty = true;
    } else if (net::online() && !locked) {
      auto *j = net::event("read");
      cJSON_AddStringToObject(j, "text", body.substring(offset, nextOffset).c_str());
      net::send(net::channel(net::usb()), j);
      readUntil = millis() + 10000;
    }
  } else if (page == ASK && y >= 252)
    answer(false);
  else if (page == PREVIEW) {
    if (y >= 259)
      transmit(true);
    else if (y >= 208 && y <= 251) {
      if (x < 120) {
        media::clear();
        change(HOME);
      } else if (media::save()) {
        media::clear();
        notice("已保存", "文件已写入 TF 卡。");
      } else {
        message("未保存", "检查 TF 卡后重试", coral);
        delay(1100);
        dirty = true;
      }
    }
  }
}
void syncReminders(cJSON *j) {
  uint32_t now = millis();
  bool available = hw::panel && page == HOME && !locked && !focusUntil && !suppress &&
                   !key && !finger && !hw::pressed();
  double count = number(j, "waiting"), alert = number(j, "alert");
  uint32_t receipt = alert > 0 && alert <= 0x7FFFFFFF ? uint32_t(alert) : 0;
  uint8_t before = reminders.waiting;
  reminders.update(now, count >= 1 && count <= 100 ? int(count) : 0, available);
  if (reminders.needsLight(receipt)) {
    // A sleeping display gets a short glance. Keep a longer user timeout intact.
    if (dark || now - activity > sleepMs - Reminders::lightMs) {
      wake();
      activity = now - (sleepMs - Reminders::lightMs);
    }
    uint32_t previous = hw::framesSent, errors = hw::csErrors;
    paint();
    if (hw::framesSent != previous && hw::csErrors == errors)
      reminders.displayed(receipt);
  } else if (before != reminders.waiting && !dark && page == HOME) {
    dirty = true;
  }
}
void doCommand(cJSON *j, bool serial) {
  int id = number(j, "id");
  String op = field(j, "op");
  if (op == "ping") {
    if (serial)
      net::usbAt = millis();
    else
      net::wifiAt = millis();
    double epoch = number(j, "epoch");
    if (epoch > 1700000000 && epoch < 4102444800.) {
      timeval t = {(time_t)epoch, 0};
      settimeofday(&t, nullptr);
    }
    if (serial == net::usb())
      syncReminders(j);
    net::status(serial, locked, !idle(), id, pageNames[page], dark, reminders, focusUntil != 0);
    return;
  }
  if (!hw::panel) {
    net::result(serial, id, "board_error");
    return;
  }
  if (op == "ack") {
    if (page == WAIT && serial == peerSerial && id == request) {
      media::clear();
      notice("主机已接收", "可返回主页，回复会自动显示。");
    }
    return;
  }
  if (op == "screen_test" && serial && idle()) {
    int m = number(j, "mode");
    if (m != SPI_MODE0 && m != SPI_MODE2 && m != SPI_MODE3) {
      net::result(true, id, "invalid");
      return;
    }
    hw::initLCD(m);
    String name = "屏幕测试  " + String(m);
    notice(name.c_str(), "你好，我是随身助手。\n点下方朗读，测试声音。");
    testingScreen = true;
  } else if (op == "orient" && serial && idle()) {
    hw::orient(!hw::flipped);
    prefs.putBool("flip", hw::flipped);
    dirty = true;
  } else if (op == "pair" && serial && idle()) {
    if (hw::pressed() || finger || key || locked) {
      net::result(true, id, "busy");
      return;
    }
    pairProposal = cJSON_Duplicate(j, true);
    pending = "pair";
    request = id;
    body = "将无线连接配对到这台电脑？";
    body += "\n";
    body += field(j, "host");
    deadline = millis() + 20000;
    change(ASK);
    return;
  } else if (!net::online() || serial != net::usb() || !idle()) {
    net::result(serial, id, "busy");
    return;
  } else if (op == "display") {
    lastTitle = field(j, "title");
    lastBody = field(j, "text");
    notice(lastTitle.c_str(), lastBody.c_str());
  } else if (op == "timer") {
    int sec = number(j, "seconds");
    if (sec < 0 || sec > 5400) {
      net::result(serial, id, "invalid");
      return;
    }
    timer(sec);
  } else if (op == "photo" || op == "voice" || op == "clip" || op == "confirm") {
    if (locked || key || finger || hw::pressed()) {
      net::result(serial, id, locked ? "locked" : "busy");
      return;
    }
    pending = op;
    peerSerial = serial;
    request = id;
    seconds = constrain((int)number(j, "seconds"), 1, 10);
    if (op == "confirm") {
      body = field(j, "text");
      if (!body.length() || width(body.c_str()) > 935 || !visible(body.c_str())) {
        net::result(serial, id, "unsupported_text");
        return;
      }
    } else {
      body = op == "photo"  ? "拍一张照片"
             : op == "clip" ? "拍摄约 3 秒无声短片"
                            : "录音 " + String(seconds) + " 秒";
      body += "并传给已连接的主机。";
    }
    deadline = millis() + 20000;
    change(ASK);
    return;
  } else if (op == "sound" && !locked && readUntil && !due(readUntil) && page == CARD) {
    readUntil = 0;
    int n = number(j, "size");
    if (n < 2 || n % 2 || n > 320000 || !media::allocate()) {
      net::result(serial, id, "invalid");
      return;
    }
    auto &io = net::channel(serial);
    uint8_t *p = (uint8_t *)media::pcm;
    int got = 0;
    bool ok = true;
    while (got < n) {
      net::result(serial, id, "ready");
      int len = min(2048, n - got);
      if (io.readBytes(p + got, len) != size_t(len)) {
        ok = false;
        break;
      }
      got += len;
    }
    ok = ok && crc32_le(0, p, n) == uint32_t(number(j, "crc")) && hw::play(media::pcm, n / 2);
    memset(p, 0, n);
    suppress = true;
    if (!ok) {
      net::result(serial, id, "sound_error");
      return;
    }
  } else {
    net::result(serial, id, "invalid");
    return;
  }
  net::result(serial, id, "ok");
}
void setup() {
  Serial.setRxBufferSize(8192);
  Serial.setTxBufferSize(8192);
  Serial.begin(921600);
  Serial.setTxTimeoutMs(1000);
  Serial.setTimeout(1600);
  // Keep existing pairing, lock and orientation settings across app-only updates.
  prefs.begin("pocket1", false);
  locked = prefs.getBool("lock", false);
  setenv("TZ", "CST-8", 1);
  tzset();
  hw::begin();
  hw::orient(prefs.getBool("flip", true));
  paint();
  net::status(true, locked, false, 0, pageNames[page], dark, reminders, false);
  net::network();
  activity = millis();
}
void loop() {
  for (int i = 0; i < 2; i++) {
    if (i && !net::tls.connected())
      continue;
    auto *j = i ? net::lan.poll(net::tls) : net::uart.poll(Serial);
    if (j) {
      doCommand(j, !i);
      cJSON_Delete(j);
    }
  }
  if (!hw::panel) {
    delay(30);
    return;
  }
  bool down = hw::pressed();
  int x = 0, y = 0;
  bool touching = hw::touch(x, y);
  if (touching && !finger && !suppress)
    ++hw::touches;
  if (down && !key && !suppress)
    ++hw::keys;
  if (suppress) {
    if (!down && !touching) {
      key = finger = suppress = false;
    }
  } else if (dark && (down || touching)) {
    wake();
    suppress = true;
  } else {
    if (touching && !finger && !down) {
      wake();
      touchDown(x, y);
    }
    if (down && !key) {
      wake();
      keyFrom = millis();
      if (touching)
        suppress = true;
    }
    if (down && key && !touching && !suppress && millis() - keyFrom >= 270 &&
        (idle() || (page == PREVIEW && media::count == 1 && !media::samples)))
      take("voice", false);
    if (!down && key && !suppress && millis() - keyFrom > 30) {
      if (page == ASK && !due(deadline) && millis() - keyFrom < 1500)
        answer(true);
      else if (page == HOME)
        change(TOOLS);
      else if (idle())
        change(HOME);
    }
    key = down;
    finger = touching;
  }
  if (page == ASK && due(deadline))
    answer(false);
  if (page == WAIT && due(deadline)) {
    if (request) {
      media::clear();
      notice("回执超时", "请在主机检查接收状态。");
    } else
      change(PREVIEW);
  }
  if (focusUntil && due(focusUntil) && idle()) {
    focusUntil = 0;
    notice("计时结束", "时间到了，休息一下吧。");
  }
  reminders.expire(millis());
  if (!dark && millis() - activity > (testingScreen ? 600000UL : sleepMs) &&
      (idle() || page == PREVIEW)) {
    hw::light(0);
    dark = true;
  }
  if (!dark && (dirty || ((page == HOME || page == PREVIEW) && millis() - rendered >= 1000)))
    paint();
  net::connect((idle() || page == PREVIEW) && !down && !touching);
  delay(12);
}
