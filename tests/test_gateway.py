import asyncio
import io
import json
import socket
import ssl
import struct
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bridge"))
import assistant as ai
import client
import hub
import link
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def jpeg():
    b = io.BytesIO()
    Image.new("RGB", (320, 240), "#40d3b5").save(b, "JPEG")
    return b.getvalue()


def envelope(n=1, voice=b"", rid=3):
    jpg = jpeg()
    raw = (struct.pack("<I", len(jpg)) + jpg) * n + voice
    return dict(
        event="capture",
        kind="clip"
        if n > 1
        else "question"
        if n and voice
        else "photo"
        if n
        else "voice",
        frames=n,
        samples=len(voice) // 2,
        elapsed=500,
        id=rid,
        size=len(raw),
        crc=zlib.crc32(raw),
    ), raw


class Gateway(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = ai.HOME, ai.SOCKET, client.SOCKET

        def restore():
            ai.HOME, ai.SOCKET, client.SOCKET = old

        self.addCleanup(restore)
        ai.HOME = Path(self.tmp.name)
        ai.SOCKET = client.SOCKET = ai.HOME / "bridge.sock"

    def test_data_home(self):
        with (
            patch.object(Path, "home", return_value=Path(self.tmp.name)),
            patch.dict(ai.os.environ, {}, clear=True),
        ):
            home = Path(self.tmp.name)
            self.assertEqual(ai.data_home(), home / ".toki")
            (home / ".pocket-one" / "inbox").mkdir(parents=True)
            self.assertEqual(ai.data_home(), home / ".pocket-one")
            (home / ".toki").mkdir()
            self.assertEqual(ai.data_home(), home / ".toki")
            ai.os.environ["TOKI_HOME"] = str(home / "custom")
            self.assertEqual(ai.data_home(), home / "custom")

    def test_toki_status(self):
        current = {"event": "status", "device": "TOKI-S3", "fw": "toki-0.2"}
        self.assertEqual(link.device_status(current), current)
        legacy = {
            "event": "status",
            "device": "prototype",
            "fw": "pocket-0.2",
            "panel": True,
            "touch": True,
            "pca9557": True,
            "es7210": True,
            "es8311": True,
        }
        status = link.device_status(legacy)
        self.assertEqual(status["device"], "TOKI-S3")
        self.assertEqual(status["fw"], legacy["fw"])
        self.assertEqual(legacy["device"], "prototype")
        self.assertIsNone(link.device_status({**legacy, "es8311": False}))
        self.assertIsNone(link.device_status({**legacy, "fw": "other"}))
        self.assertIsNone(link.device_status({**legacy, "event": "capture"}))

    def test_uart_bytes(self):
        import os
        import pty

        a, b = pty.openpty()
        self.addCleanup(os.close, a)
        self.addCleanup(os.close, b)
        serial = link.SerialIO(os.ttyname(b), baud=115200)
        self.addCleanup(serial.close)
        m, payload = envelope()
        worker = hub.thread(os.write, a, link.packet(m) + payload)
        self.assertEqual(link.read_event(serial), (m, payload))
        worker.join(2)
        serial.sendall(link.packet({"op": "ping"}))
        self.assertEqual(os.read(a, 100), link.packet({"op": "ping"}))

    def test_recordings(self):
        for n, v in [(1, b""), (0, b"\x00" * 32000), (1, b"\x00" * 16000), (3, b"")]:
            meta, b = envelope(n, v)
            m, raw = link.read_event(io.BytesIO(link.packet(meta) + b))
            info, d, pcm = ai.save(m, raw)
            self.assertEqual(pcm, v)
            self.assertEqual((d / "photo.jpg").exists(), n > 0)
            if n > 1:
                avi = (d / "clip.avi").read_bytes()
                self.assertEqual(avi[:4], b"RIFF")
                self.assertEqual(avi.count(b"\xff\xd8"), n)
        self.assertEqual(len(hub.Hub().call(dict(op="inbox"))["items"]), 4)

    def test_bad_inputs(self):
        m, b = envelope()
        with self.assertRaises(ValueError):
            link.read_event(io.BytesIO(link.packet(m) + b[:-1] + b"1"))
        with self.assertRaises(EOFError):
            link.read_event(io.BytesIO(link.packet(m) + b[:-1]))
        with self.assertRaises(ValueError):
            link.read_event(io.BytesIO(link.packet({"size": 10000000})))
        with self.assertRaises(ValueError):
            ai.unpack(m, b[:-1])
        with self.assertRaises(ValueError):
            link.authenticate(
                io.BytesIO(link.packet({"event": "auth", "token": "wrong"})), "right"
            )
        with self.assertRaises(ValueError):
            link.packet({"text": "a" * 5000})
        self.assertEqual(hub.Hub().call(dict(op="photo"))["state"], "offline")

    def test_local_intent(self):
        self.assertEqual(ai.local_action("倒计时二十五分钟")[2], 1500)
        self.assertIsNone(ai.local_action("倒计时九十一分钟"))
        self.assertIsNone(ai.local_action("其实十分钟"))
        self.assertIsNone(ai.local_action("发送这些内容"))
        self.assertEqual(ai.local_action("帮我记录今天的工作")[0], "语音备忘")

    def test_pair_and_tls(self):
        cfg = link.provision(ai.HOME, "127.0.0.1")
        self.assertLess(
            len(link.packet(dict(op="pair", ssid="w" * 32, password="x" * 63, **cfg))),
            3500,
        )
        host = link.server_tls(ai.HOME)
        peer = ssl.create_default_context(cadata=cfg["ca"])
        peer.maximum_version = ssl.TLSVersion.TLSv1_2
        a, b = socket.socketpair()

        def remote():
            with host.wrap_socket(a, server_side=True) as s:
                link.authenticate(s.makefile("rb"), cfg["token"])
                s.sendall(b"paired")

        thread = hub.thread(remote)
        with peer.wrap_socket(b, server_hostname=cfg["host"]) as s:
            s.sendall(link.packet({"event": "auth", "token": cfg["token"]}))
            self.assertEqual(s.recv(64), b"paired")
        thread.join(2)

    def test_mcp_roundtrip(self):
        a, b = socket.socketpair()
        self.addCleanup(b.close)
        self.addCleanup(a.close)
        gateway = hub.Hub()
        dev = gateway.usb = hub.Device(a, "USB")
        stream = a.makefile("rb")
        self.addCleanup(stream.close)

        def run():
            try:
                dev.run(stream)
            except (EOFError, ConnectionError):
                pass

        hub.thread(run)
        commands = []

        def fake_board():
            try:
                with b.makefile("rb") as f:
                    while True:
                        line = f.readline()
                        if not line:
                            return
                        cmd = json.loads(line[4:])
                        op = cmd["op"]
                        rid = cmd.get("id", 0)
                        commands.append(op)
                        if op == "ping":
                            b.sendall(
                                link.packet(
                                    dict(event="status", device="TOKI-S3", id=0)
                                )
                            )
                        elif op == "photo":
                            m, p = envelope(1, b"", rid)
                            b.sendall(link.packet(m) + p)
                        elif op == "sound":
                            raw = bytearray()
                            while len(raw) < cmd["size"]:
                                b.sendall(
                                    link.packet(
                                        dict(event="result", id=rid, state="ready")
                                    )
                                )
                                raw += f.read(min(2048, cmd["size"] - len(raw)))
                            assert zlib.crc32(raw) == cmd["crc"]
                            b.sendall(
                                link.packet(dict(event="result", id=rid, state="ok"))
                            )
                        elif op != "ack":
                            status = {"confirm": "declined", "voice": "locked"}.get(
                                op, "ok"
                            )
                            b.sendall(
                                link.packet(dict(event="result", id=rid, state=status))
                            )
            except OSError:
                pass

        hub.thread(fake_board)
        with hub.Local(str(ai.SOCKET), hub.Client) as srv:
            srv.hub = gateway
            hub.thread(srv.serve_forever)
            try:
                for i in range(20):
                    if dev.active():
                        break
                    time.sleep(0.02)
                self.assertTrue(dev.active())
                self.assertEqual(dev.request("sound", pcm=b"0" * 5200)["state"], "ok")
                asyncio.run(self.mcp())
                self.assertIn("ack", commands)
                self.assertNotIn("clip", commands)
            finally:
                srv.shutdown()
                b.shutdown(socket.SHUT_RDWR)

    async def mcp(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(ai.ROOT / "bridge" / "server.py")],
            env={"TOKI_HOME": str(ai.HOME)},
        )
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {tool.name for tool in (await s.list_tools()).tools}
                self.assertEqual(
                    names,
                    {
                        "toki_status",
                        "toki_display",
                        "toki_confirm",
                        "toki_timer",
                        "toki_inbox",
                        "toki_wait",
                        "toki_read",
                        "toki_photo",
                        "toki_record",
                        "toki_clip",
                    },
                )

                async def call(name, **kwargs):
                    reply = await s.call_tool("toki_" + name, kwargs)
                    return reply

                self.assertEqual(
                    (await call("status")).structuredContent["transport"], "USB"
                )
                self.assertEqual(
                    (
                        await call("display", title="测试", text="已连接")
                    ).structuredContent["state"],
                    "ok",
                )
                self.assertEqual(
                    (await call("confirm", question="发送？")).structuredContent[
                        "state"
                    ],
                    "declined",
                )
                self.assertIn("locked", (await call("record")).content[0].text)
                self.assertEqual((await call("photo")).content[1].type, "image")
                items = (await call("inbox")).structuredContent["items"]
                self.assertEqual(
                    (await call("read", item_id=items[0]["id"])).content[1].type,
                    "image",
                )
                self.assertNotEqual(
                    (await call("read", item_id="../../")).content[0].type, "image"
                )
                self.assertTrue((await call("timer", seconds=-5)).isError)

                async def later():
                    await asyncio.sleep(0.3)
                    new = ai.private(ai.HOME / "inbox" / "20260101-000000-deadbeef")
                    (new / "item.json").write_text(
                        json.dumps(dict(id="incoming", origin="device", reply="done"))
                    )

                task = asyncio.create_task(later())
                self.assertEqual(
                    (await call("wait", seconds=3)).structuredContent["id"], "incoming"
                )
                await task


if __name__ == "__main__":
    unittest.main()
