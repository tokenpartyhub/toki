#!/bin/zsh
set -eu
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    echo "请先按照 README.md 的安装说明安装桥接环境。"
    exit 1
fi
exec .venv/bin/python -u - <<'PY'
import os
import sys
from serial.tools import list_ports

sys.path.insert(0, "bridge")
from client import call

status = call("status")
if status.get("device") == "TOKI-S3":
    print("Toki 已连接", status["fw"], status["transport"])
    sys.exit(0)
if status.get("state") != "bridge_offline":
    sys.exit("桥接已在运行，正在等待 Toki。若换了 USB 口，请先关闭原桥接再打开。")
ports = [p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x303A, 0x1001)]
if not ports:
    sys.exit("没有找到 Toki 原生 USB 串口。请检查数据线和接口。")
if len(ports) != 1:
    sys.exit("检测到多个 Espressif 设备，请按 README.md 手动指定 Toki 端口。")
print("正在连接", ports[0], "。保留本窗口，按 Control-C 停止。")
os.execv(sys.executable, [sys.executable, "-u", "bridge/hub.py", "--usb", ports[0]])
PY
