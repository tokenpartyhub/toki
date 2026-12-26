"""Manual, non-capturing MCP check for the Toki BOOT key."""

import asyncio
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def test_button() -> bool:
    server = Path(__file__).resolve().parents[1] / "bridge" / "server.py"
    params = StdioServerParameters(command=sys.executable, args=[str(server)])
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer) as client,
    ):
        await client.initialize()

        async def call(tool, **fields):
            result = await client.call_tool("toki_" + tool, fields)
            if result.isError or not result.structuredContent:
                raise RuntimeError(tool)
            return result.structuredContent

        first = await call("status")
        print("start", first, flush=True)
        if (
            first.get("transport") != "USB"
            or first.get("device") != "TOKI-S3"
            or first["busy"]
            or first["locked"]
            or "keys" not in first
        ):
            print("请先通过 USB 连接 Toki，关闭隐私锁并处理待发送的预览。")
            return False
        info = await call(
            "display",
            title="按键测试",
            text=(
                "短按 BOOT 回到主页。\n"
                "等几秒，出现请你确认，\n"
                "再短按一次同一个键。\n\n"
                "不要按复位键。"
            ),
        )
        print("instructions", info, flush=True)
        if info.get("state") != "ok":
            return False
        # A first press leaves the card. Only a separate second press can approve.
        end = time.monotonic() + 900
        while time.monotonic() < end:
            await asyncio.sleep(1.5)
            status = await call("status")
            if (
                status.get("transport") != "USB"
                or status.get("busy")
                or status.get("locked")
                or status["uptime"] < first["uptime"]
            ):
                print("device changed or busy", status, flush=True)
                return False
            if status["keys"] > first["keys"] and status["page"] == "home":
                break
        else:
            print("等待 BOOT 键超时，未发出确认请求。", flush=True)
            return False
        print("ready", status, flush=True)
        started = time.monotonic()
        reply = await call(
            "confirm", question="请再短按一次刚才的按键。只验证本次按键，不拍照录音。"
        )
        print("answer", reply, round(time.monotonic() - started, 2), flush=True)
        if reply.get("state") not in ("approved", "declined"):
            print("确认请求被中断或设备忙。本次未授权。", flush=True)
            return False
        await asyncio.sleep(4.4)
        after = await call("status")
        print("end", after, flush=True)
        if after.get("transport") != "USB" or after["uptime"] < status["uptime"]:
            return False
        passed = reply["state"] == "approved" and after["keys"] > status["keys"]
        print("verified", passed, flush=True)
        # A user who already navigated away should keep their new page.
        if after.get("page") != "home":
            return passed
        print(
            await call(
                "display",
                title="按键测试通过" if passed else "本次未确认",
                text="已收到一次实体键确认。\n没有执行其他操作。\n点主页可继续使用。"
                if passed
                else "未收到有效的按键确认。\n没有执行其他操作。",
            ),
            flush=True,
        )
        return passed


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(test_button()) else 1)
