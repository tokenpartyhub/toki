"""Run the Pebble panel with synthetic questions on an idle USB-connected Toki."""

import argparse
import secrets
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bridge"))
import pebble
from client import call


def main():
    parser = argparse.ArgumentParser(
        description="Toki 待答提醒实机自检，不读写真实 T3 项目"
    )
    parser.add_argument("--pebble", required=True, type=Path, help="可信的 Pebble 仓库")
    ui = pebble.load_ui(parser.parse_args().pebble)
    from companion import Card

    questions = [
        Card(
            "fixture",
            "local",
            "模拟",
            "等你回答",
            request=secrets.token_hex(12),
            question="测试",
        )
        for _ in range(2)
    ]
    cards = []
    project = SimpleNamespace(cards=lambda: cards, path="fixture", write=False)
    panel = pebble.build_panel(ui, project, None, notify=True)
    initial = call("status")
    if "alerts" not in initial or initial["waiting"]:
        sys.exit("请连接支持提醒的空闲 Toki，先处理现有问题。")
    base = initial["alerts"]

    def observe(label, condition, seconds=12):
        deadline = time.monotonic() + seconds
        refresh = 0
        while time.monotonic() < deadline:
            s = call("status")
            if (
                s.get("transport") != "USB"
                or s.get("device") != "TOKI-S3"
                or s.get("page") != "home"
                or s["locked"]
                or s["focus"]
                or s["busy"]
                or s["uptime"] < initial["uptime"]
                or any(
                    s[k] != initial[k]
                    for k in ("touches", "keys", "playbacks", "cs_errors")
                )
            ):
                raise SystemExit("设备状态改变，请在空闲主页重试。")
            if time.monotonic() >= refresh:
                panel.refresh()
                refresh = time.monotonic() + 3
            if condition(s):
                print(
                    label,
                    {
                        k: s[k]
                        for k in (
                            "uptime",
                            "dark",
                            "waiting",
                            "alerts",
                            "lcd_writes",
                            "cs_errors",
                        )
                    },
                    flush=True,
                )
                return s
            time.sleep(0.25)
        raise SystemExit("未观察到 " + label)

    try:
        start = observe("空闲息屏", lambda s: s["dark"], 80)
        cards.append(questions[0])
        first = observe(
            "新问题亮屏",
            lambda s: (
                s["waiting"] == 1
                and not s["dark"]
                and s["alerts"] == base + 1
                and s["lcd_writes"] > start["lcd_writes"]
            ),
        )
        observe(
            "同一问题保持息屏",
            lambda s: (
                s["dark"]
                and s["waiting"] == 1
                and s["alerts"] == base + 1
                and s["uptime"] >= first["uptime"] + 16
            ),
            24,
        )
        cards.append(questions[1])
        observe(
            "两个问题",
            lambda s: s["waiting"] == 2 and not s["dark"] and s["alerts"] == base + 2,
        )
        cards.pop(0)
        observe("已回答一个", lambda s: s["waiting"] == 1 and s["alerts"] == base + 2)
        cards.clear()
        observe("自动清除", lambda s: s["waiting"] == 0 and s["alerts"] == base + 2)
    finally:
        panel.publisher.update(())


if __name__ == "__main__":
    main()
