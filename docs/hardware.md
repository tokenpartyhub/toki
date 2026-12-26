# Toki 固件与硬件

目标硬件为 ESP32-S3 N16R8，16 MB Flash、8 MB OPI PSRAM。应用使用原生 USB Serial/JTAG（303A:1001）。刷写前核对实际引脚与外围芯片，仅凭 USB 标识、芯片型号和容量无法确认主板兼容。

| 模块 | 接线 |
| --- | --- |
| I²C | SDA 1、SCL 2。PCA9557 在 0x19 控制屏幕片选、功放与镜头电源，触摸地址 0x38 |
| ST7789 | 竖屏 240 × 320，SPI 模式 2、20 MHz，MOSI 40、CLK 41、DC 39、背光 42 低电平点亮 |
| ES7210 / ES8311 | 地址分别为 0x41、0x18。I²S MCLK 38、BCLK 14、WS 13、输入 12、输出 45 |
| GC2145 | 摄像头与屏幕保持原装配关系。DVP 引脚和时序见 [board.h](../src/board.h) |
| TF 卡 | 一线模式 CLK 47、CMD 48、D0 21 |
| 实体键 | GPIO0 为 BOOT，GPIO10 预留给 R4 拇指键，均为低电平有效 |

## 选择设备

从项目根目录操作。用数据线接入 USB-C，先识别设备。选择桥接环境或下方的独立构建环境均可列出端口。

```sh
.venv/bin/python -m serial.tools.list_ports -v
```

将环境变量 `PORT` 设为实际串口路径。以下路径仅作示例。已刷兼容固件时可直接启动桥接。

```sh
PORT=/dev/cu.usbmodemXXXX
.venv/bin/python bridge/hub.py --usb "$PORT"
```

## 本地构建

使用独立的 Python 3.12 环境运行 PlatformIO 与 esptool。默认从 Mac 本机的 STHeiti Medium 生成自用中文字形，也可以向构建命令传入有使用许可的字体路径。

```sh
python3.12 -m venv .venv-build
.venv-build/bin/python -m pip install -r requirements-build.txt
./tools/build.sh
(cd dist && shasum -a 256 -c SHA256)
```

输出合并镜像 `dist/Toki-S3.bin` 和 `dist/SHA256`。若需替换构建工具，可设置 `PIO_BIN`、`ESP_PYTHON` 和 `TOKI_PYTHON`。生成字库与固件仅保存在本机。

## 写入与校验

先在设备上处理未发送的预览，退出桥接和串口监视器。端口检测会使设备复位。以下命令只检查芯片、容量、启动与加密状态，不写入镜像。

```sh
.venv-build/bin/python tools/flash.py --port "$PORT"
```

从已有兼容固件升级时，以下命令先比对设备的分区表和默认启动槽配置。匹配后，只写入 0x10000 起始的 app0，再重启回读校验。保留 NVS 内的方向、隐私锁和配对信息。若布局不匹配就停止，请核对设备和构建配置。

```sh
.venv-build/bin/python tools/flash.py --port "$PORT" --update-app
```

**整包写入会覆盖原程序和 NVS 中的配对、隐私锁及方向设置，不做备份。** 仅在首次安装或明确需要重新刷写时执行。

```sh
.venv-build/bin/python tools/flash.py --port "$PORT" --write
```

合并镜像从 0x0 写入，写完校验整包。重启后再比对镜像中除 NVS 区域以外的内容。单独执行 `--verify` 会重启设备并校验当前构建，不写入。

## 操作与自检

USB 朝上，镜头和扬声器朝下。若方向需要调整，可点「工具 → 翻转屏幕」。常规页面约 65 秒熄屏，第一次触摸唤醒。保持 USB 桥接运行，另开终端进行色条测试，点「主页」退出。

```sh
.venv/bin/python bridge/client.py screen_test '{"mode":2}'
```

双击[测试实体键.command](../测试实体键.command)。在测试卡片短按 BOOT 返回主页，等出现「请你确认」再短按同一个键。程序只发一次确认请求，不录音、不拍照。按键计数增加且收到对应的 `approved` 回执才算通过。20 秒未操作会自动拒绝。

按住右下角或 BOOT 说话，松开后预览。拍照后按住实体键可补充语音问题。语音最长约 12 秒，静音短片目标为 3 秒 12 帧。TF 保存短片时使用 JPEG 序列，Mac 收件箱使用 AVI。未发送或未存卡的预览在断电后会丢失。
