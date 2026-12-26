// Desktop regression sample built from the same renderer used by the board.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
using namespace std;
#define UI_SIM
namespace hw {
uint16_t pixels[240 * 320];
void flush() {}
} // namespace hw
#include "../src/display.h"
using namespace ui;
int main() {
  start("Wi-Fi", false);
  home(false, "09:41", "按住侧键也能说话");
  fwrite(hw::pixels, 2, 240 * 320, stdout);
  start("USB", false);
  recording(false);
  rect(14, 174, 136, 12, coral);
  rect(14, 208, 70, 4, jade);
  fwrite(hw::pixels, 2, 240 * 320, stdout);
  start("Wi-Fi", false);
  text(12, 44, "托奇助手", jade);
  text(12, 80, "我已记下桌面上的零件。照片和语音已保存在这台电脑上。", white, 1, 7, 232);
  tile(10, 253, 65, 50, "主页");
  tile(83, 253, 72, 50, "朗读");
  tile(163, 253, 67, 50, "首屏");
  fwrite(hw::pixels, 2, 240 * 320, stdout);
}
