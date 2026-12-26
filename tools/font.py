"""Build private device glyphs from a locally installed CJK font. No font download."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

src = sys.argv[1] if len(sys.argv) > 1 else "/System/Library/Fonts/STHeiti Medium.ttc"
out = Path(__file__).resolve().parents[1] / "src" / "font_data.h"
font = ImageFont.truetype(src, 16)
# A sorted, indexed GB2312 repertoire plus punctuation; blanks use half-width.
chars = {chr(i) for i in range(32, 127)} | set("·…—°℃，。！？：、。（）×→「」")
for a in range(0xB0, 0xF8):
    for b in range(0xA1, 0xFF):
        chars.update(bytes([a, b]).decode("gb2312", "ignore"))
with out.open("w") as f:
    f.write(
        "#pragma once\nstatic const uint16_t glyphID[]={"
        + ",".join(str(ord(i)) for i in sorted(chars))
        + "};\nstatic const uint8_t glyph[][64]={\n"
    )
    for c in sorted(chars):
        im = Image.new("L", (16, 16))
        l, t, r, b = font.getbbox(c)
        ImageDraw.Draw(im).text(
            ((16 - r - l) // 2, (16 - t - b) // 2), c, font=font, fill=255
        )
        bs = im.tobytes()
        f.write(
            "{"
            + ",".join(
                str(sum(((bs[k + j] + 42) // 85) << (6 - 2 * j) for j in range(4)))
                for k in range(0, 256, 4)
            )
            + "},\n"
        )
    f.write("};\n")
