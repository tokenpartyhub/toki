#!/bin/zsh
set -eu
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    echo "请先按 README.md 安装桥接环境。"
    exit 1
fi
echo "请保持 USB 桥接运行，短按 BOOT 回到主页。看到「请你确认」再短按一次同一个键。"
exec .venv/bin/python -u tools/check_button.py
