#!/usr/bin/env python3
"""testcard.py -- a visible probe picture, so a successful decode is obvious.

A black probe looks exactly like "the bootloader ignored PARAM": both show an empty
screen. This draws a card that can only be there if S-Boot decoded the new logo.

Constraints that decide the design (measured, not guessed):
  * the picture is resized to 1536 wide by the builder, and must not reach the trap
    block's rows (2041..2048), so the card is 1536 x 2041;
  * at quality 100, subsampling 0 the whole JPEG must end before 0x20000 (131,072 B).
    Hard-edged bright bars cost too much -- red/green/blue at full value was 148,448 B
    and got refused. Dim bars (120) fit with slack.

Usage:
    python3 tools/testcard.py --out /tmp/testcard.jpg
    python3 tools/testcard.py --out /tmp/testcard.jpg --brightness 120
"""
from __future__ import annotations

import argparse
from pathlib import Path

W, H = 1536, 2041            # 2049 rows of wide geometry minus the 8 trap rows
COLOURS = ((1, 0, 0), (0, 1, 0), (0, 0, 1))   # three vertical bars


def build(path: Path, brightness: int = 120) -> Path:
    from PIL import Image
    img = Image.new("RGB", (W, H), (0, 0, 0))
    px = img.load()
    cols = [(c[0] * brightness, c[1] * brightness, c[2] * brightness) for c in COLOURS]
    n = len(cols)
    for y in range(H):
        for x in range(W):
            px[x, y] = cols[(x * n) // W]
    img.save(path, format="JPEG", quality=100, subsampling=0)
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("/tmp/testcard.jpg"))
    ap.add_argument("--brightness", type=int, default=120,
                    help="bar level 0-255; above ~130 the JPEG passes 0x20000 (default 120)")
    args = ap.parse_args()
    p = build(args.out, args.brightness)
    print(f"wrote {p} ({p.stat().st_size:,} bytes) -- red, green, blue vertical bars")
    print("Build with:  python3 t815/assemble.py --stock ... --art " + str(p) + " --out dist")


if __name__ == "__main__":
    main()
