# Toki 的 Mac 桥接

以下命令均从仓库根目录执行。先按[首页](../README.md)安装 Python 依赖。USB 桥接和屏幕卡片不需要模型密钥。

## 本机语音与照片识字

朗读使用 macOS 的「婷婷」中文语音。中文转写使用 [Vosk 小模型](https://alphacephei.com/vosk/models)。首次使用转写时下载一次模型并核对摘要。

```sh
mkdir -p .local
curl -fL https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip -o .local/speech.zip
echo "3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba  .local/speech.zip" | shasum -a 256 -c - && unzip -qo .local/speech.zip -d .local
```

照片识字使用 Vision。编译辅助程序需要包含 FoundationModels 的 macOS SDK 和 Swift 工具链。

```sh
mkdir -p .local
swiftc -parse-as-library bridge/native.swift -o .local/native
.local/native check
```

`unavailable` 表示系统生成模型不可用。此时仍可使用本机转写、OCR、计时和收件箱。语音样例包括「倒计时五分钟」和「记一下，下次带上数据线」。

## 接入模型

使用 MCP 时，Agent 可自行调用 [Toki 的工具](../SYSTEM.md)。需要从设备主动提问时，桥接也可直接连接兼容 Chat Completions 的接口。环境变量在启动桥接的终端里设置。更换设置后重新启动桥接。

| 环境变量 | 用途 |
| --- | --- |
| `TOKI_CHAT_URL` | 完整的 HTTPS 请求地址。开发环境也可用本机回环 HTTP 地址 |
| `TOKI_MODEL` | 接口可用的模型名称 |
| `TOKI_KEY` | 可选的访问令牌，仅在运行环境中提供 |
| `TOKI_VISION` | 显式设为 `1` 才向此模型发送图片 |
| `TOKI_HOME` | 自定义本机收件箱与桥接套接字的根目录 |

配置外部接口后，问题转写和识别出的图片文字可发送给该服务。即使未启用图片上传，文字也可能包含敏感信息。MCP 客户端读取历史记录时有独立的数据访问权限。

默认用户目录为 `~/.toki`。升级时若已存在旧版收件箱、桥接或配对记录，且新目录尚未创建，程序会继续使用原目录。可以在运行桥接和 MCP 客户端时统一设置 `TOKI_HOME`。保存在 `inbox` 的内容不会自动清除。

## 无线配对

使用同一个允许设备互访的 2.4 GHz 局域网。停止占用串口的桥接，将 `PORT` 设为[设备实际端口](hardware.md#选择设备)，将 `LAN_IP` 设为 Mac 的局域网 IPv4 地址。

```sh
.venv/bin/python bridge/hub.py --usb "$PORT" --pair "$LAN_IP"
.venv/bin/python bridge/hub.py --wifi
```

按终端提示输入网络名和密码。核对设备屏幕上的 Mac 地址后，在 20 秒内短按 BOOT。桥接在配对地址的 TCP 19443 端口监听，使用本地证书和随机令牌。请勿映射到公网。无线配对完成后可以同时带上 `--usb "$PORT"` 和 `--wifi`，设备优先使用活跃的有线连接。换地址或证书后需重新配对。

## 常见状态

| 状态 | 处理 |
| --- | --- |
| `bridge_offline` | 启动桥接，检查 MCP 与桥接是否使用相同的数据目录 |
| `offline` | 桥接正在运行，尚未收到设备心跳。检查线材、端口和固件 |
| `busy` | 在设备上处理预览或当前确认请求，避免断电丢失未发送内容 |
| `locked` | 在设备工具页手动解除隐私锁 |
| `declined` | 本次没有获批，取消依赖这次授权的操作 |
