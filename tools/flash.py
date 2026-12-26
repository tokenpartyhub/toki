"""Check and program the selected Toki board over the S3 USB Serial/JTAG port."""

import argparse
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

from serial.tools import list_ports

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "dist" / "Toki-S3.bin"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", help="exact ESP32-S3 USB Serial/JTAG port")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--update-app",
        action="store_true",
        help="verify layout and replace only app0, keeping settings",
    )
    modes.add_argument(
        "--write", action="store_true", help="replace app and NVS without backup"
    )
    modes.add_argument(
        "--verify",
        action="store_true",
        help="verify installed firmware without writing",
    )
    args = parser.parse_args()
    ports = list(list_ports.comports())
    for p in ports:
        if p.vid:
            print(p.device, p.description, hex(p.vid), hex(p.pid))
    if not args.port:
        if args.write or args.verify or args.update_app:
            parser.error("explicit verified USB port required")
        if not any(p.vid for p in ports):
            print("No USB serial devices")
        return
    selected = [
        p for p in ports if p.device == args.port and (p.vid, p.pid) == (0x303A, 0x1001)
    ]
    if len(selected) != 1:
        parser.error("expected an Espressif USB Serial/JTAG port (303A:1001)")
    image = BIN.read_bytes()
    if (
        hashlib.sha256(image).hexdigest()
        != (BIN.parent / "SHA256").read_text().split()[0]
    ):
        raise SystemExit("incorrect firmware checksum")

    def tool(*cmd):
        p = subprocess.run(
            [
                sys.executable,
                "-m",
                "esptool",
                "--chip",
                "esp32s3",
                "--port",
                args.port,
                *cmd,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=145,
            check=False,  # Print esptool's diagnostic before raising below.
        )
        print(p.stdout, flush=True)
        p.check_returncode()
        return p.stdout

    info = tool("flash_id")
    if "ESP32-S3" not in info or "Detected flash size: 16MB" not in info:
        raise SystemExit("unexpected chip or flash size")
    cfg = tool("get_security_info")
    if "Secure Boot: Disabled" not in cfg or "Flash Encryption: Disabled" not in cfg:
        raise SystemExit("firmware format not verified for this board")
    if args.update_app:
        app = image[0x10000:]
        if not app.startswith(b"\xe9") or len(app) > 0x640000:
            raise SystemExit("unexpected app0 format or size")
        with tempfile.TemporaryDirectory() as work:
            table = Path(work) / "partitions.bin"
            ota = Path(work) / "ota.bin"
            program = Path(work) / "app0.bin"
            table.write_bytes(image[0x8000:0x9000])
            ota.write_bytes(image[0xE000:0x10000])
            program.write_bytes(app)
            # Only the known layout and the default boot slot can be updated in place.
            tool("verify_flash", "0x8000", str(table), "0xe000", str(ota))
            tool("--baud", "460800", "write_flash", "0x10000", str(program))
            tool("verify_flash", "0x10000", str(program))
        return
    if args.write:
        # esptool checks the digest of the entire merged image before reset.
        tool("--baud", "460800", "write_flash", "0x0", str(BIN))
    if args.write or args.verify:
        # default_16MB.csv: Preferences initializes NVS at first boot.
        # Check every other byte, including bootloader, table, OTA data and app.
        with tempfile.TemporaryDirectory() as work:
            first = Path(work) / "boot-and-partitions.bin"
            second = Path(work) / "ota-and-app.bin"
            first.write_bytes(image[:0x9000])
            second.write_bytes(image[0xE000:])
            tool("verify_flash", "0x0", str(first), "0xe000", str(second))


if __name__ == "__main__":
    main()
