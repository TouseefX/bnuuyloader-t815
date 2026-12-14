"""block_forge.py -- generate a full-size T815 trap-block JPEG for offline tests.

The JPEG covers the real 2048x2049 geometry. Its 8x8 RGB block at x=0, y=2041
maps to the heap header at 0x24F00000 after S-Boot decodes it. The decoder is
nonlinear and does not match Pillow's pixel output; use tools/trap_search.py for
measurements against S-Boot's own decoder.

Safety: a non-zero block can alter the allocator header. It is refused by default.
`--lab-only` opts into generating a research JPEG; this script emits no PARAM or tar,
and the result is not safe-to-flash evidence. Do not use a lab JPEG as a device PARAM.

Usage:
    python3 tools/block_forge.py --value 0 --out /tmp/black.jpg
    python3 tools/block_forge.py --value 66 --lab-only --verify \
        --sboot stock/sboot.bin --out /tmp/lab.jpg
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

import PIL.Image as Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from full_decode import LARGE_BASE, decode  # noqa: E402

WIDE_W, WIDE_H = 2048, 2049
BLOCK_Y0, BLOCK_H = 2041, 8      # the 8 rows of the DCT block that ends at row 2048
BLOCK_X0, BLOCK_W = 0, 8


def build(value: int, art: Path | None = None, lab_only: bool = False) -> bytes:
    if value and not lab_only:
        raise SystemExit(
            "non-zero trap images are research-only, not safe-to-flash.\n"
            "To generate a JPEG candidate for offline analysis, pass --lab-only.\n"
            "This creates a JPEG only; it does not build or authorize a PARAM image."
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


def measure(sboot: bytes, jpeg: bytes) -> tuple[str, str, int]:
    """Decode with S-Boot's own decoder and return the actual head/status/faults."""
    uc, status, _r0, faults, _stats = decode(sboot, jpeg, sp_malloc=1, watch=False)
    head = bytes(uc.mem_read(LARGE_BASE, 16)).hex()
    return head, status, len(faults)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--value", type=int, required=True,
                    help="the value to place in bytes 0..11 (0..255)")
    ap.add_argument("--out", type=Path, default=Path("/tmp/wide-trapped.jpg"))
    ap.add_argument("--art", type=Path, default=None, help="optional picture")
    ap.add_argument("--verify", action="store_true",
                    help="run the real S-Boot decoder and print its actual result")
    ap.add_argument("--sboot", type=Path,
                    help="matching sboot.bin; required with --verify")
    ap.add_argument("--lab-only", action="store_true",
                    help="allow non-zero research JPEGs; never safe-to-flash")
    args = ap.parse_args()

    if not 0 <= args.value <= 255:
        ap.error("--value must be 0..255")

    data = build(args.value, args.art, lab_only=args.lab_only)
    args.out.write_bytes(data)
    print(f"wrote {args.out} ({len(data)} bytes)")
    print(f"  block colour {args.value} over rows {BLOCK_Y0}..{BLOCK_Y0+BLOCK_H-1}, "
          f"columns {BLOCK_X0}..{BLOCK_X0+BLOCK_W-1}")

    if args.verify:
        if not args.sboot:
            ap.error("--verify requires --sboot /path/to/sboot.bin")
        got, status, faults = measure(args.sboot.read_bytes(), data)
        print(f"  S-Boot status: {status}; faults: {faults}")
        print(f"  actual heap head: {got}")
        print("  decoder result only; this does not establish allocator or boot safety")
        if status != "returned" or faults:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
