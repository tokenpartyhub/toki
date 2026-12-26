"""USB / LAN gateway. Single local process, no Internet listener by default."""

import argparse
import fcntl
import getpass
import json
import os
import queue
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
import wave
import zlib
from concurrent.futures import ThreadPoolExecutor

import assistant as ai
from link import (
    SerialIO,
    authenticate,
    device_status,
    packet,
    provision,
    read_event,
    server_tls,
)
from reminders import Questions


def thread(target, *args):
    t = threading.Thread(target=target, args=args, daemon=True)
    t.start()
    return t


class Device:
    def __init__(self, transport, name, questions=None):
        self.questions = questions
        self.transport = transport
        self.name = name
        self.status = {}
        self.last = 0
        self.lock = threading.RLock()
        self.pending = {}
        self.seq = 0
        self.stop = threading.Event()
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.busy = threading.Lock()

    def send(self, message):
        with self.lock:
            self.transport.sendall(packet(message))

    def heartbeat(self):
        try:
            while not self.stop.is_set():
                with self.lock:
                    fields = self.questions.heartbeat() if self.questions else {}
                    self.send({"op": "ping", "epoch": int(time.time()), **fields})
                self.stop.wait(4)
        except OSError:
            self.stop.set()

    def request(self, op, timeout=6, pcm=None, **fields):
        if self.stop.is_set():
            raise ConnectionError("device disconnected")
        with self.busy:
            self.seq += 1
            req = self.seq
            replies = self.pending[req] = queue.Queue()
            try:
                if pcm:
                    with self.lock:
                        self.send(
                            {
                                "op": op,
                                "id": req,
                                "size": len(pcm),
                                "crc": zlib.crc32(pcm),
                            }
                        )
                        for i in range(0, len(pcm), 2048):
                            state = replies.get(timeout=4)
                            if state.get("state") != "ready":
                                return state
                            self.transport.sendall(pcm[i : i + 2048])
                else:
                    self.send(dict(op=op, id=req, **fields))
                return replies.get(timeout=timeout)
            except queue.Empty:
                return {"state": "timeout"}
            finally:
                self.pending.pop(req, None)

    def answer(self, info, directory, pcm):
        try:
            title, text, sec = ai.process(info, directory, pcm)
            if title == "计时":
                out = self.request("timer", seconds=sec)
                if out.get("state") == "ok":
                    return
            # Do not turn an old request into an unsolicited screen update.
            self.request("display", title=title, text=text[:550])
        except Exception as exc:  # noqa: BLE001 - isolate optional speech and model backends
            print("Local processing:", type(exc).__name__, flush=True)
            if not self.stop.is_set():
                self.request(
                    "display",
                    title="已保存",
                    text="本次未能完成识别，请在电脑收件箱查看。",
                )

    def play(self, text):
        try:
            audio = ai.speak(text)
            if audio:
                response = self.request("sound", timeout=15, pcm=audio)
                if response.get("state") != "ok":
                    print("Playback:", response.get("state", "no response"), flush=True)
        except (
            OSError,
            ValueError,
            EOFError,
            wave.Error,
            subprocess.SubprocessError,
        ) as exc:
            print("Playback:", type(exc).__name__, flush=True)

    def handle(self, meta, payload):
        event = meta.get("event")
        rid = meta.get("id", 0)
        if (status := device_status(meta)) is not None:
            if self.questions:
                self.questions.acknowledge(status.get("alert_shown"))
            self.status = status
            self.last = time.monotonic()
        elif event == "capture":
            info, directory, pcm = ai.save(meta, payload)
            self.send({"op": "ack", "id": rid})
            if not rid:
                self.worker.submit(self.answer, info, directory, pcm)
            else:
                meta = {"state": "received", **info}
        elif event == "read":
            self.worker.submit(self.play, str(meta.get("text", ""))[:96])
        if rid in self.pending:
            self.pending[rid].put(meta)

    def run(self, stream):
        thread(self.heartbeat)
        try:
            while not self.stop.is_set():
                meta, data = read_event(stream)
                if meta:
                    self.handle(meta, data)
        finally:
            self.stop.set()
            for q in list(self.pending.values()):
                q.put({"state": "disconnected"})
            self.worker.shutdown(wait=False, cancel_futures=True)
            self.transport.close()

    def active(self):
        return (
            not self.stop.is_set()
            and time.monotonic() - self.last < 25
            and bool(self.status)
        )


class Hub:
    def __init__(self):
        self.usb = self.wifi = None
        self.gate = threading.Lock()
        self.questions = Questions()

    def serial(self, port):
        while True:
            try:
                io = SerialIO(port)
                self.usb = Device(io, "USB", self.questions)
                self.usb.run(io)
            except (OSError, ValueError, EOFError, KeyError, TypeError):
                time.sleep(3)

    def lan(self, server, token, ctx):
        while True:
            conn, _ = server.accept()
            try:
                conn.settimeout(6)
                with (
                    ctx.wrap_socket(conn, server_side=True) as tls,
                    tls.makefile("rb") as stream,
                ):
                    authenticate(stream, token)
                    tls.settimeout(50)
                    self.wifi = Device(tls, "Wi-Fi", self.questions)
                    self.wifi.run(stream)
            except (OSError, ValueError, EOFError, TypeError, KeyError):
                conn.close()

    def call(self, d):
        dev = next((v for v in (self.usb, self.wifi) if v and v.active()), None)
        op = d["op"]
        if op == "questions":
            self.questions.replace(d["source"], d["keys"])
            if not dev:
                return {"state": "offline"}
            return {"state": "ok" if "alert_shown" in dev.status else "upgrade"}
        if op == "inbox":
            directory = ai.HOME / "inbox"
            files = sorted(directory.glob("*/item.json"), reverse=True)
            return {
                "items": [
                    json.loads(p.read_text())
                    for p in files[: max(1, min(int(d.get("limit", 6)), 20))]
                ]
            }
        if not dev:
            return {"state": "offline"}
        if op == "status":
            return {**dev.status, "transport": dev.name}
        if not self.gate.acquire(False):
            return {"state": "busy"}
        try:
            if op == "display":
                return dev.request(
                    op, title=str(d["title"])[:12], text=str(d["text"])[:550]
                )
            if op == "timer":
                sec = int(d["seconds"])
                if not 0 <= sec <= 5400:
                    raise ValueError("invalid duration")
                return dev.request(op, seconds=sec)
            if op == "confirm":
                text = str(d["text"]).strip()
                # A decision must fit completely on one screen, including CJK.
                if not text or len(text) > 55 or not text.isprintable():
                    raise ValueError("single line, 1-55 characters")
                return dev.request(op, timeout=27, text=text)
            if op in {"photo", "clip", "voice"}:
                return dev.request(
                    op, timeout=56, seconds=max(1, min(10, int(d.get("seconds", 5))))
                )
            if op == "orient" and dev.name == "USB":
                return dev.request(op)
            if op == "screen_test" and dev.name == "USB" and d.get("mode") in (0, 2, 3):
                return dev.request(op, mode=d["mode"])
            raise ValueError("invalid action")
        finally:
            self.gate.release()


class Client(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            self.connection.settimeout(65)
            result = self.server.hub.call(json.loads(self.rfile.readline(8192)))
        except (KeyError, TypeError, ValueError, OSError, OverflowError) as e:
            result = {"state": "error", "reason": type(e).__name__}
        self.wfile.write(json.dumps(result, ensure_ascii=False).encode() + b"\n")


class Local(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


def pair(port, addr):
    # Pair only over a live USB session with the new firmware.
    io = SerialIO(port)
    try:
        io.sendall(packet({"op": "ping"}))
        io.io.timeout = 2
        for _ in range(30):
            event, _ = read_event(io.io)
            if device_status(event) and event.get("panel"):
                break
        else:
            raise ConnectionError("Toki firmware not detected")
        ssid = input("2.4 GHz Wi-Fi SSID > ")
        pw = getpass.getpass("Wi-Fi password > ")
        if not 1 <= len(ssid.encode()) <= 32 or not 1 <= len(pw.encode()) <= 63:
            raise ValueError("SSID or password length")
        with tempfile.TemporaryDirectory(dir=ai.HOME) as tmp:
            from pathlib import Path

            stage = Path(tmp)
            config = provision(stage, addr, True)
            print("短按 Toki 实体键确认配对（20 秒内）", flush=True)
            io.sendall(packet(dict(op="pair", id=9, ssid=ssid, password=pw, **config)))
            io.io.timeout = 24
            reply, _ = read_event(io.io)
            if reply.get("state") != "paired":
                raise ValueError("pairing not accepted")
            for name in ("key.pem", "server.pem", "pair.json"):
                (stage / name).replace(ai.HOME / name)
        print("Paired. Device restarting.")
    finally:
        io.close()


def main():
    os.umask(0o077)
    ai.private(ai.HOME)
    ap = argparse.ArgumentParser()
    ap.add_argument("--usb", metavar="SERIAL_PORT")
    ap.add_argument("--wifi", action="store_true", help="listen only on the paired IP")
    ap.add_argument("--pair", metavar="PRIVATE_IPV4")
    args = ap.parse_args()
    if not (args.usb or args.wifi):
        ap.error("choose --usb PORT and/or --wifi")
    lock = (ai.HOME / "owner").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if args.pair:
        if not args.usb:
            ap.error("--pair requires --usb")
        return pair(args.usb, args.pair)
    hub = Hub()
    if args.wifi:
        cfg = json.loads((ai.HOME / "pair.json").read_text())
        server = socket.create_server((cfg["host"], cfg["port"]), backlog=2)
        thread(hub.lan, server, cfg["token"], server_tls(ai.HOME))
    if args.usb:
        thread(hub.serial, args.usb)
    ai.SOCKET.unlink(missing_ok=True)
    with Local(str(ai.SOCKET), Client) as local:
        local.hub = hub
        print("Toki bridge ready", flush=True)
        try:
            local.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            ai.SOCKET.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
