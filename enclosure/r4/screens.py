"""Capture the same CJK glyph renderer as the target. Input is a C++ build of screen.cpp."""

import base64
import itertools
import struct
import subprocess
import tempfile
from pathlib import Path

p = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / "display"
    subprocess.run(
        ["c++", "-std=c++17", p.parents[1] / "tools" / "screen.cpp", "-o", binary],
        check=True,
    )
    raw = subprocess.check_output([binary])
assert len(raw) == 240 * 320 * 2 * 3
encoded = bytearray()
for color, g in itertools.groupby(struct.iter_unpack("<H", raw)):
    n = sum(1 for x in g)
    encoded.extend(struct.pack("<HH", n, color[0]))
(p / "display.rle").write_bytes(base64.b64encode(encoded))
