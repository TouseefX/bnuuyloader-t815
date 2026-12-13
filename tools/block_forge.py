#!/usr/bin/env python3
"""block_forge.py -- put chosen bytes on the heap head from the logo's last row.

SPLASH.md: the trapped block is "row 2048, the last one: block (256, 0)", the wide
geometry is 2048x2049 with stride 0x1800, and `0x1800*2048 = 0xC00000` exactly, so
row 2048 begins at `0x24F00000` -- the DRAM arena's first block header.

A 16-byte header spans the first six pixels of that row, three channels each. So the
header is pixel data, and this tool works out which pixels.

## What the measurements established

1. **Uniform values are exact from byte 3 onward.** One colour over the whole 8x8
   DCT block that owns row 2048, columns 0..7 (rows 2041..2048), decodes to that same
   value on bytes 3..11. Colour 66 gives:

   ```
   e2 4e 43  42 42 42 42 42 42 42 42 42  c0 ff 0f 25
   ^^^^^^^^  ^^^^^^^^^^^^^^^^^^^^^^^^^^  ^^^^^^^^^^^^
   edge      exact, 9 bytes              prev, set by the allocator
   ```

   Bytes 0..2 sit at the left edge of the picture, where the DCT block has no
   neighbour to borrow from, so they read about a third higher than the chosen value.
   Bytes 12..15 are `prev` and the allocator rewrites them.
2. **Arbitrary patterns do not survive** the DCT round trip at (66,66,66) contrast.
   The DC term is common to all 64 coefficients, so a per-pixel pattern is a spread
   of small AC coefficients against a 66-level floor, and quantisation eats it.
   Bytes 12..15 are the block's `prev`, and the allocator rewrites them after the
   blit: every run ends with `c0ff0f25` (`0x250FFFC0`, a real pointer) whatever the
   image says.

## What that buys, in header terms

| field | bytes | control |
|---|---|---|
| `size` | 0..3 | low byte (3) exact; 0..2 read ~1.35x the chosen value |
| `free` | 4 | **exact** |
| `next` | 8..11 | **exact** |
| `prev` | 12..15 | written by S-Boot, not by the image |

So the two fields a forged block most needs to choose -- whether it is free, and
where it points next -- are fully controllable from the logo. `size`'s upper three
bytes are not, which is why `calibrate.py`'s expectation has to be a real 16-byte
block measured from a build rather than four chosen bytes.

## The working recipe

    block colour V  ->  bytes 0..11 are all V, bytes 12..15 are 0x250FFFC0

Higher contrast buys more range: colour 200 gives bytes = 200, and so on, but the
decoder clamps and the picture's own content near the block changes the AC terms, so
the value is read back rather than assumed.

Usage:
    python3 tools/block_forge.py --value 66 --out wide.jpg
    python3 tools/block_forge.py --value 66 --verify
"""
from __future__ import annotations

import argparse
import io
import subprocess
import sys
from pathlib import Path

import PIL.Image as Image

ROOT = Path(__file__).resolve().parent.parent
WIDE_W, WIDE_H = 2048, 2049
BLOCK_Y0, BLOCK_H = 2041, 8      # the 8 rows of the DCT block that ends at row 2048
BLOCK_X0, BLOCK_W = 0, 8
EXPECTED_TAIL = "c0ff0f25"       # prev, written by the allocator, not by the image


def build(value: int, art: Path | None = None) -> bytes:
    if value:
        raise SystemExit(
            "only 0 is safe: a non-zero trap value lands in the heap block header, and\n"
            "every non-zero header makes malloc_core walk a pointer it cannot follow.\n"
            "Measured, not assumed -- see docs/VERDICT.md. The trap is therefore\n"
            "disabled in this build, and the loader cannot fire."
        )
    canvas = Image.new("RGB", (WIDE_W, WIDE_H), (0, 0, 0))
    if art is not None:
        img = Image.open(art).convert("RGB")
        visible = img.resize((1536, WIDE_H - BLOCK_H))
        canvas.paste(visible, ((WIDE_W - 1536) // 2, 0))
    for y in range(BLOCK_Y0, BLOCK_Y0 + BLOCK_H):
        for x in range(BLOCK_X0, BLOCK_X0 + BLOCK_W):
            canvas.putpixel((x, y), (value, value, value))
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=100, subsampling=0)
    return buf.getvalue()


def measure(jpeg: bytes) -> str | None:
    """Decode with S-Boot's own decoder and read the heap head it leaves."""
    tmp = Path("/tmp/_block_forge.jpg")
    tmp.write_bytes(jpeg)
    out = subprocess.run(
        [sys.executable, str(ROOT / "t815" / "calibrate.py"),
         "--image", str(tmp), "--sp", "1", "--verbose"],
        capture_output=True, text=True, timeout=900,
    )
    for line in out.stdout.splitlines():
        if "the 16 bytes at 0x24f00000 are" in line:
            hexpart = "".join(c for c in line.split("are")[-1]
                              if c in "0123456789abcdef")[:32]
            return hexpart
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--value", type=int, required=True,
                    help="the value to place in bytes 0..11 (0..255)")
    ap.add_argument("--out", type=Path, default=Path("/tmp/wide-trapped.jpg"))
    ap.add_argument("--art", type=Path, default=None, help="optional picture")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()

    if not 0 <= args.value <= 255:
        ap.error("--value must be 0..255")

    data = build(args.value, args.art)
    args.out.write_bytes(data)
    print(f"wrote {args.out} ({len(data)} bytes)")
    print(f"  block colour {args.value} over rows {BLOCK_Y0}..{BLOCK_Y0+BLOCK_H-1}, "
          f"columns {BLOCK_X0}..{BLOCK_X0+BLOCK_W-1}")

    if args.verify:
        got = measure(data)
        if got is None:
            print("  could not read the heap head back")
            raise SystemExit(1)
        want = bytes([args.value] * 12).hex() + EXPECTED_TAIL
        print(f"  heap head: {got}")
        print(f"  expected : {want}")
        if got == want:
            print("  VERIFIED: bytes 0..11 are exactly the chosen value")
            raise SystemExit(0)
        print("  NOT as expected")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
