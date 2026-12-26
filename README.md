![Toki · TokenParty 随身 AI 助手](docs/toki.svg)

# Toki 托奇

**Toki 是一台能握在手里的 AI 助手。** 拍一张照片，按住侧键说出问题，松开后先在屏幕上预览。点「发送给助手」，Mac 会把照片和语音放进同一条记录。连接的 Agent 可以读出内容，把答案送回屏幕，你也可以点「朗读」。

机身负责采集、显示和确认。Mac 负责语音转写、文字识别和模型连接。桌面用 USB-C，配对后可通过同一局域网内的 Wi-Fi 连接。

[官网与交互演示](https://tokenpartyhub.github.io/toki-site/) · [联动 T3 Pebble](docs/pebble.md) · [开始使用](#开始使用) · [系统与 10 个 MCP 工具](SYSTEM.md) · [固件与硬件](docs/hardware.md) · [机身设计](enclosure/r4/README.md) · [实机记录](HARDWARE-TEST.md)

## 开始使用

准备一台安装 Python 3.12 的 Mac 和一台已运行兼容固件的设备。首次安装固件请先阅读[硬件说明](docs/hardware.md)。

```sh
git clone https://github.com/tokenpartyhub/toki.git
cd toki
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./启动Toki.command
```

用数据线接入设备，保持桥接窗口打开。日常可以双击 [启动Toki.command](启动Toki.command)。该入口只启动本地桥接，不会重刷设备。若电脑接入了多个开发板，请[手动指定 USB 端口](docs/hardware.md#选择设备)。

在项目根目录另开一个终端，查询状态并发送第一张卡片。

```sh
.venv/bin/python bridge/client.py status
.venv/bin/python bridge/client.py display '{"title":"你好，我是托奇","text":"我已连接到这台电脑。点朗读，试试我的声音。"}'
```

看到 `TOKI-S3` 和 `USB` 表示有线连接正常。卡片可翻页和朗读。要启用中文语音识别、照片识字或直接问答，请看[配置 Mac](docs/mac.md)。

## 有问题等你回答时再提醒

打开 [联动 Pebble](联动Pebble.command) 并选一个 T3 项目。只读模式就能用 Toki 0.3 接收提醒。你可以继续手头的工作，遇到一个新的待答问题，Toki 会在主页显示数量。问题正文留在电脑和 Pebble。答复后提示自动撤下。无需第二台设备也能运行[只读提醒](docs/pebble.md#只读提醒)。

## 用 T3 Pebble 接手一条口述

想让 T3 在你手头忙的时候接着做事，可以先把现场问题、完成标准和操作限制一起说给 Toki。Mac 转写后，双击 [联动 Pebble](联动Pebble.command)，选择项目，启用导入与发送。点「＋ 新想法 → 从 Toki 导入」，核对草稿和目录后再创建任务。完成后在 Pebble 对照验证依据，回到现场复核。详见[联动与测试](docs/pebble.md)。

## 给 Agent 一双眼睛

在桥接运行时执行 `.venv/bin/python tools/mcp_config.py`，将输出的 `toki` 配置加入可信的 stdio MCP 客户端。可以先对 Agent 说这句话。

> 看一下 Toki 是否在线。等我发来一张零件照片，找出型号，把结果用两行中文发回屏幕。

| 想做的事 | Agent 使用的工具 |
| --- | --- |
| 检查连接，送回一张卡片 | `toki_status`、`toki_display` |
| 等待你主动提交，查看过往记录 | `toki_wait`、`toki_inbox`、`toki_read` |
| 请求一次拍照、录音或短片 | `toki_photo`、`toki_record`、`toki_clip` |
| 请求实体键确认，设置倒计时 | `toki_confirm`、`toki_timer` |

**采集由你决定。** 远程采集需要在设备上逐次短按 BOOT 确认，20 秒内未操作会自动拒绝。用户主动发送的历史记录保存在 Mac 上，已授权的 MCP 客户端可以读到原始媒体。仅连接可信客户端。

## 原型进度

- **已在 0.3 原型机验证**　真实 T3 提问经 Mac 和 USB 送达 Toki，回复后自动清除。已检查重复提醒、专注计时和连接中断。
- **已在 0.2 原型机验证**　触摸、朗读、录音、转写、拍照、短片、计时、USB 和按键授权。照片和短片当前采用 320 × 240 分辨率。
- **当前源码**　Toki 固件与 Mac 桥接可独立构建。新桥接兼容 0.2 原型机。局域网配对与 TF 卡操作仍需在真机上完整验证。
- **R4 机身**　80 × 81.5 × 16 mm，左侧为主板和屏幕组件，右侧预留电池与拇指键，后盖内置引磁环。电源与装配仍处于评审阶段。请下载 [交互爆炸图](enclosure/r4/review.html) 后在本地浏览器打开，或查看 [STEP 装配](enclosure/r4/Toki-R4.step)。

## 开发

固件、桥接和机械设计分别在 [src](src)、[bridge](bridge) 和 [enclosure/r4](enclosure/r4)。桥接测试使用模拟设备和隔离的临时收件箱，不需要连接硬件。

```sh
.venv/bin/python -m unittest discover -s tests -v
```

ES7210 与 ES8311 驱动沿用 Espressif 的 [Apache 2.0 许可](src/vendor/LICENSE) 和 [来源说明](src/vendor/NOTICE)。设备数据、配对密钥、本地模型与字库不随仓库分发。
