"""Open a trusted T3 Pebble checkout with a local Toki transcript picker."""

import argparse
import importlib
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from assistant import HOME
from PIL import Image, ImageDraw
from reminders import Publisher


@dataclass(frozen=True)
class Note:
    stamp: str
    text: str

    def draft(self):
        return (
            "现场口述（请核对转写）\n"
            + self.text
            + "\n\n请按上面的需求处理。回复时分开写明完成项、验证依据和待我复核的部分。"
        )


def recent(inbox):
    """Return up to four completed device submissions. Never include OCR or media."""
    notes = []
    for folder in sorted(inbox.iterdir(), reverse=True) if inbox.is_dir() else []:
        key = folder.name
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{8}", key):
            continue
        source = folder / "item.json"
        if folder.is_symlink() or source.is_symlink():
            continue
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("id") != key:
            continue
        if data.get("origin") != "device" or "reply" not in data:
            continue
        value = data.get("text")
        if not isinstance(value, str):
            continue
        text = " ".join(value.split())
        if not text or not text.isprintable():
            continue
        note = Note(
            f"{key[4:6]}/{key[6:8]}  {key[9:11]}:{key[11:13]}:{key[13:15]}", text
        )
        if len(note.draft()) <= 500:
            notes.append(note)
        if len(notes) == 4:
            break
    return notes


def build_panel(ui, project, inbox, host=None, *, notify=False):
    """Keep Pebble's editor, confirmation, permissions and delivery logic intact."""

    class TokiPanel(ui.Panel):
        def __init__(self):
            super().__init__(project, host)
            self.publisher = Publisher()
            self.notify = notify
            self.muted = notify
            self.toki_state = "offline"

        def refresh(self):
            changed = super().refresh()
            if self.notify:
                last = self.toki_state
                self.toki_state = self.publisher.update(
                    self.cards if self.active else ()
                )
                changed |= self.page == "home" and last != self.toki_state
            return changed

        def toggle_reminders(self):
            self.notify = not self.notify
            if self.notify:
                self.refresh()
            else:
                self.publisher.update(())

        def can_import(self):
            return (
                self.project.write
                and self.page == "edit"
                and self.card is None
                and not self.draft
            )

        def pick(self):
            if self.can_import():
                self.notes = recent(inbox)
                self.go("toki")

        def choose(self, note):
            if (
                self.page == "toki"
                and self.project.write
                and self.card is None
                and not self.draft
            ):
                self.edit(note.draft(), new=True)
                self.notes = []

        def draw(self):
            if self.page != "toki":
                image = super().draw()
                if self.page == "home":
                    state = {"ok": "开", "upgrade": "待升级"}.get(
                        self.toki_state, "离线"
                    )
                    self.btn(
                        195,
                        77,
                        113,
                        56,
                        "Toki " + (state if self.notify else "关"),
                        self.toggle_reminders,
                        self.notify,
                        size=19,
                    )
                if self.can_import():
                    self.btn(262, 69, 194, 54, "从 Toki 导入", self.pick, size=22)
                return image

            self.revision = self.revision % 0xFFFFFFFF + 1
            self.keys = []
            image = Image.new("RGB", (480, 800), ui.BG)
            self.pen = ImageDraw.Draw(image)
            self.text(26, 48, "Toki · 取一条口述", 29, ui.HOT)
            self.text(26, 103, "仅填入文字，检查后才能创建任务。", 22, ui.SUB)
            for i, note in enumerate(self.notes):
                y = 148 + i * 131
                self.btn(24, y, 432, 119, "", lambda n=note: self.choose(n))
                self.text(44, y + 28, note.stamp, 20, ui.SUB)
                lines = ui.wrap(note.text, 22, 364)
                for row, line in enumerate(lines[:2]):
                    self.text(
                        44,
                        y + 62 + row * 30,
                        line + ("…" if row and len(lines) > 2 else ""),
                        22,
                    )
            if not self.notes:
                self.text(26, 211, "暂无可导入的语音转写", 27)
                self.text(26, 268, "请在 Toki 发送一条语音，", 23, ui.SUB)
                self.text(26, 308, "等 Mac 转写完成后刷新。", 23, ui.SUB)
            self.back("edit")
            self.btn(194, 703, 262, 72, "刷新", self.reload_notes)
            return image

        def reload_notes(self):
            self.notes = recent(inbox)

    return TokiPanel()


def watch(ui, project):
    """Headless mode never opens a write-enabled panel or submits to T3."""
    publisher = Publisher()
    last = None
    try:
        while True:
            try:
                cards = project.cards()
            except ui.ERRORS:
                publisher.update(())
                state = "T3 暂不可用"
            else:
                status = publisher.update(cards)
                state = {
                    "ok": "提醒已连接，按 Control-C 停止",
                    "upgrade": "请升级 Toki 固件",
                }.get(status, "等待 Toki 设备和桥接")
            if state != last:
                print(state, flush=True)
                last = state
            time.sleep(4)
    except KeyboardInterrupt:
        pass
    finally:
        publisher.update(())


def load_ui(checkout):
    # Resolve sibling imports within the supplied checkout, never a pip package.
    folder = checkout.expanduser().resolve() / "bridge"
    for name in ("panel.py", "companion.py", "t3_pebble.py"):
        if not (folder / name).is_file():
            raise ValueError("请用 --pebble 指向可信的 T3 Pebble 仓库根目录。")
    sys.path.insert(0, str(folder))
    try:
        ui = importlib.import_module("panel")
        if Path(ui.__file__).resolve() != (folder / "panel.py").resolve():
            raise ValueError("模块冲突，请用独立的 Python 进程启动。")
        return ui
    finally:
        sys.path.pop(0)


def main():
    parser = argparse.ArgumentParser(
        description="Toki × T3 Pebble · 口述草稿和待答提醒"
    )
    parser.add_argument(
        "--pebble", type=Path, required=True, help="可信的 T3 Pebble 本地仓库"
    )
    parser.add_argument("--project", type=Path, required=True, help="T3 已有项目的目录")
    parser.add_argument(
        "--allow-send", action="store_true", help="启用导入及 Pebble 确认后发送"
    )
    parser.add_argument("--ssh", help="已验证主机密钥的 Pebble 板端 SSH 目标")
    parser.add_argument(
        "--notify",
        action="store_true",
        help="在 Toki 主页显示待答数，启动时关闭 Pebble 提示音",
    )
    parser.add_argument(
        "--watch", action="store_true", help="只读提醒，保持本窗口运行，无需打开面板"
    )
    args = parser.parse_args()
    if args.watch and (args.allow_send or args.ssh):
        parser.error("--watch 为独立只读模式，不能搭配 --allow-send 或 --ssh。")
    if not args.project.expanduser().is_dir():
        parser.error("请指定已有项目目录。")
    try:
        ui = load_ui(args.pebble)
        project = ui.Project(args.project, write=args.allow_send)
        if args.watch:
            return watch(ui, project)
        panel = build_panel(ui, project, HOME / "inbox", args.ssh, notify=args.notify)
        try:
            (ui.board if args.ssh else ui.window)(panel)
        finally:
            if panel.notify:
                panel.publisher.update(())
    except (ValueError, OSError, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
