#!/usr/bin/env python3
"""head_search.py -- search the trap block with S-Boot's own decoder as the oracle.

Pillow is not a valid oracle here: the same JPEG decoded by Pillow and by S-Boot's
decoder produced different last-row bytes (Pillow 6a..  vs S-Boot). A block searched
against Pillow passed its own checks and failed the real one. So the search calls the
real decoder.

To make that affordable, the candidate image is small: the header lives in row 0 of
the decode, so only the first block row matters. The image is 16 wide x 9 tall, which
is exactly one 16x16 MCU column and one-ish block row, and it is padded to a real JPEG
that still exercises the same DCT path. Every decode is cached by image hash.

Usage:
    python3 tools/head_search.py --sboot /path/sboot.bin --trials 200
    python3 tools/head_search.py --report
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "t815"))
sys.path.insert(0, str(ROOT / "tools"))

CACHE = Path("/tmp/head_search_cache.json")
SIZE_MAX = 0x1FFFB0
LO, HI = 0x23E00000, 0x25100000


def jpeg_from(block, w=16, h=9):
    """A tiny JPEG whose first block row carries `block` (8x8x3) at rows 0..7."""
    from PIL import Image
    img = Image.new("RGB", (w, h), (0, 0, 0))
    px = img.load()
    for y in range(8):
        for x in range(8):
            px[x, y] = tuple(int(v) for v in block[y][x])
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=100, subsampling=0)
    return buf.getvalue()


def decode_real(sboot: bytes, jpeg: bytes) -> bytes:
    """Run S-Boot's decoder on `jpeg` and return the 16 bytes at the arena header."""
    from calibrate import probe
    r = probe(sboot, jpeg, 1)
    return bytes(r["head_after"])


def fields(h: bytes):
    return (int.from_bytes(h[0:4], "little"), h[4], int.from_bytes(h[8:12], "little"))


def cost(h: bytes) -> float:
    s, f, n = fields(h)
    c = 0.0
    if s > SIZE_MAX:
        c += (s - SIZE_MAX) / SIZE_MAX * 100
    elif s < 1:
        c += 100
    if f == 0:
        c += 30
    if n < LO:
        c += (LO - n) / 65536.0
    elif n >= HI:
        c += (n - HI) / 65536.0
    return c


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sboot", type=Path, default=Path("/home/user/sboot/x/sboot.bin"))
    ap.add_argument("--trials", type=int, default=200)
    args = ap.parse_args()

    sboot = args.sboot.read_bytes()
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}

    def oracle(block) -> bytes:
        j = jpeg_from(block)
        k = hashlib.sha256(j).hexdigest()
        if k not in cache:
            cache[k] = decode_real(sboot, j).hex()
            CACHE.write_text(json.dumps(cache))
        return bytes.fromhex(cache[k])

    import numpy as np
    rng = np.random.default_rng(1)
    t0 = time.time()
    best = None
    for t in range(args.trials):
        blk = np.zeros((8, 8, 3), dtype=int)
        blk[:, :, 1] = 128
        blk[:, :, 0] = rng.integers(0, 40, (8, 8))
        blk[:, :, 2] = rng.integers(0, 40, (8, 8))
        h = oracle(blk)
        c = cost(h)
        if best is None or c < best[0]:
            best = (c, h, blk.copy())
        print(f"  trial {t}: header {h.hex()} fields {fields(h)} cost {c:.2f}", flush=True)
        if c == 0:
            break
    print(f"\nbest cost {best[0]:.2f} after {time.time() - t0:.1f}s")
    print("best header:", best[1].hex(), fields(best[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
