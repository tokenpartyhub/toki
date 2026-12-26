#!/bin/zsh
set -eu
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  echo "请先按 README.md 安装 Toki 的 Python 环境。"
  exit 1
fi
export PATH="$HOME/.local/bin:$PATH"
if ! command -v t3 >/dev/null; then
  echo "请先在 Mac 上安装 T3 CLI 并打开 T3 Code。"
  exit 1
fi
pebble_dir="${TOKI_PEBBLE:-$PWD/../t3-pebble}"
if [[ ! -f "$pebble_dir/bridge/panel.py" ]]; then
  if [[ -f ".local/pebble-path" ]]; then
    pebble_dir="$(cat .local/pebble-path)"
  fi
  if [[ ! -f "$pebble_dir/bridge/panel.py" ]]; then
    pebble_dir="$(osascript -e 'POSIX path of (choose folder with prompt "选择可信的 T3 Pebble 源码目录，将使用其中的面板程序。")')" || exit 0
  fi
fi
pebble_dir="$(cd "$pebble_dir" && pwd -P)"
project_dir="$(osascript -e 'POSIX path of (choose folder with prompt "选择要在 T3 中处理任务的已有项目。")')" || exit 0
mode="$(osascript - "$pebble_dir" "$project_dir" <<'APPLESCRIPT'
on run argv
  set info to "将运行以下 T3 Pebble 面板" & return & item 1 of argv & return & return & "任务项目" & return & item 2 of argv & return & return & "Toki 主页将静默显示待答数量，可点面板上的 Toki 按钮关闭。启用导入后，核对内容再向 T3 提交任务或回答。"
  return button returned of (display dialog info with title "Toki × T3 Pebble" buttons {"取消", "只读", "启用导入与发送"} default button "只读" cancel button "取消")
end run
APPLESCRIPT
)" || exit 0
flags=(--notify)
if [[ "$mode" == "启用导入与发送" ]]; then
  flags+=(--allow-send)
  echo '请点「＋ 新想法 → 从 Toki 导入」。检查目录和全文后，点「创建并开始」才会发送。'
fi
exec .venv/bin/python bridge/pebble.py --project "$project_dir" --pebble "$pebble_dir" "${flags[@]}"
