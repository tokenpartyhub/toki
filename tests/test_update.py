"""Exercise the app-only updater without accessing any device."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import flash


class AppUpdateTests(unittest.TestCase):
    def update(self, *, matching=True):
        # A synthetic image with distinguishable NVS, OTA and app bytes.
        self.app = b"\xe9test"
        data = bytes(0x9000) + b"N" * 0x5000 + b"O" * 0x2000 + self.app
        self.calls = []

        def tool(cmd, **kwargs):
            command = cmd[7:]
            self.calls.append(command)
            if "write_flash" in command:
                self.assertEqual(command[-3:-1], ["write_flash", "0x10000"])
                self.assertEqual(Path(command[-1]).read_bytes(), self.app)
            if command[0] == "verify_flash" and command[1] == "0x8000":
                self.assertEqual(Path(command[2]).read_bytes(), bytes(0x1000))
                self.assertEqual(command[3], "0xe000")
                self.assertEqual(Path(command[4]).read_bytes(), b"O" * 0x2000)
                if not matching:
                    return subprocess.CompletedProcess(cmd, 1, stdout="mismatch")
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=(
                    "ESP32-S3 Detected flash size: 16MB Secure Boot: Disabled Flash Encryption: Disabled"
                ),
            )

        with tempfile.TemporaryDirectory() as folder:
            img = Path(folder) / "Toki-S3.bin"
            img.write_bytes(data)
            (img.parent / "SHA256").write_text(hashlib.sha256(data).hexdigest())
            port = SimpleNamespace(
                device="fake", vid=0x303A, pid=0x1001, description="fixture"
            )
            with (
                patch.object(flash, "BIN", img),
                patch.object(flash.list_ports, "comports", return_value=[port]),
                patch.object(
                    sys, "argv", ["flash.py", "--port", "fake", "--update-app"]
                ),
                patch.object(flash.subprocess, "run", side_effect=tool),
                patch("builtins.print"),
            ):
                flash.main()

    def test_app_region_only(self):
        self.update()
        self.assertEqual(self.calls[2][:2], ["verify_flash", "0x8000"])
        self.assertEqual(self.calls[3][2:4], ["write_flash", "0x10000"])
        self.assertEqual(self.calls[4][:2], ["verify_flash", "0x10000"])

    def test_mismatched_layout_never_writes(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.update(matching=False)
        self.assertFalse(any("write_flash" in cmd for cmd in self.calls))
