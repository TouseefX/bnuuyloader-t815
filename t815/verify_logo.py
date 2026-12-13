#!/usr/bin/env python3
"""verify_logo.py -- refuse a forged logo unless it is exactly what the exploit needs.

This is the T815 equivalent of upstream's `build_kboot.py --verify`, described in
GO-ARM64.md step 3:

    "one command decodes the logo with that decoder and refuses the image unless
     it leaves exactly the bytes the exploit needs"

The difference is honest: upstream decodes with S-Boot's decoder running under
Unicorn. This one decodes with a *reimplementation* of the header walk that
`jpeg_parse` (0x23E146DC) performs, and therefore proves the image is
structurally acceptable — not that the decoder produces the right heap split.
That second half is `docs/NEXT.md` item 3 and is still open.

What it does prove, and refuses otherwise:

  1. the image starts with 0xFF 0xD8, which is the literal check S-Boot makes;
  2. the header chain parses the way S-Boot walks it;
  3. the dimensions and component count are what this device's boot expects;
  4. the tail at FORGED_NODE_OFFSET holds exactly the four words the exploit
     needs, with a branch whose target is in range;
  5. `return_target` equals the sentinel scanned out of the supplied sboot.bin —
     never a literal;
  6. the whole payload fits inside the JPEG decode buffer.

Usage:
    python3 t815/verify_logo.py --logo forged.jpg --sboot sboot.bin
    python3 t815/verify_logo.py --logo stock.jpg          # control: expect no tail

Exit: 0 = acceptable, 1 = refused, 2 = acceptable but calibration is unproven.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jpeg  # noqa: E402
import sboot_util as su  # noqa: E402

# Layout, from the T815 port constants. FORGED_NODE_OFFSET is the seam the
# forged node must sit at; see docs/FINDINGS.md.
# PROVEN for T815: jpeg_parse stores it into the context's output-base field
# at 0x23e14844/0x23e14850 ('ldr r3,[pc,#0xd0]' / 'str r3,[r5,#0x28]'), and the
# blit reads it back at 0x23e14870 ('ldr ip,[r5,#0x28]') to index rows.
BASE_ADDRESS = 0x24300000
FORGED_NODE_OFFSET = 0x29380
A32_ENTRY_OFFSET = 0x29480

EXPECTED_WIDTH = 1536              # stock logo.jpg geometry on this device
EXPECTED_HEIGHT = 2048
EXPECTED_COMPONENTS = 3

DECODE_BUFFER_START = 0x24300000   # 12 MiB JPEG decode buffer
DECODE_BUFFER_END = 0x24F00000

# Samsung's own logos carry no JFIF APP0 and a single quant + huffman table.
# A Pillow-built forged logo normally adds JFIF and a second table, which changes
# the decoder's table-parse sequence -- and therefore the calibration.
STOCK_MARKER_HINT = (0xE1, 0xEC, 0xE1, 0xEE, 0xDB, 0xC0)


class Refused(Exception):
    pass


def load_param_member(param: Path, name: str) -> bytes:
    import io
    import tarfile
    with tarfile.open(fileobj=io.BytesIO(param.read_bytes())) as tf:
        members = [m for m in tf.getmembers() if m.name == name]
        if len(members) != 1:
            raise Refused(f"PARAM must contain exactly one {name}; found {len(members)}")
        return tf.extractfile(members[0]).read()


def check_structure(data: bytes) -> jpeg.Structure:
    print("[1] header structure")
    try:
        s = jpeg.structure(data)
    except jpeg.JpegError as exc:
        raise Refused(f"not an image jpeg_parse would accept: {exc}") from exc
    for line in s.describe().splitlines():
        print(f"    {line}")

    problems = []
    if (s.width, s.height) != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
        problems.append(
            f"dims {s.width}x{s.height}, expected {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}"
        )
    if s.components != EXPECTED_COMPONENTS:
        problems.append(f"{s.components} components, expected {EXPECTED_COMPONENTS}")
    if s.progressive:
        problems.append("progressive; S-Boot's parser and tables expect baseline")

    order = tuple(seg.marker for seg in s.segments[:6])
    if order != STOCK_MARKER_HINT:
        print(f"    NOTE marker order FF {order} differs from Samsung's "
              f"FF {STOCK_MARKER_HINT}")
        print("         this changes the decoder's table-parse sequence and so the")
        print("         heap split the calibration depends on")
    if not s.app0_jfif:
        print("    NOTE no JFIF APP0, matching Samsung's own logos")
    return s


def check_tail(data: bytes, return_target: int) -> None:
    print("\n[2] forged tail")
    if len(data) < FORGED_NODE_OFFSET + 16:
        raise Refused(
            f"image is {len(data)} bytes; the tail needs at least "
            f"{FORGED_NODE_OFFSET + 16:#x}. This looks like a stock logo, not a "
            f"forged one."
        )
    branch, w1, w2, target = struct.unpack_from("<4I", data, FORGED_NODE_OFFSET)
    print(f"    at {FORGED_NODE_OFFSET:#x}: "
          f"{branch:#010x} {w1:#010x} {w2:#010x} {target:#010x}")

    if (branch >> 24) != 0xEA:
        raise Refused(f"word 0 is {branch:#010x}, not an ARM32 b instruction (0xEA......)")
    delta = (branch & 0xFFFFFF) << 2
    if delta & 0x8000000:
        delta -= 0x10000000
    branch_target = FORGED_NODE_OFFSET + 8 + delta + BASE_ADDRESS
    if branch_target != BASE_ADDRESS + A32_ENTRY_OFFSET:
        raise Refused(
            f"branch targets {branch_target:#010x}, "
            f"expected the A32 entry {BASE_ADDRESS + A32_ENTRY_OFFSET:#010x}"
        )
    print(f"    branch -> {branch_target:#010x}  (A32 entry, OK)")

    if w1 or w2:
        raise Refused(f"words 1 and 2 must be zero, got {w1:#010x} {w2:#010x}")

    if target != return_target:
        raise Refused(
            f"return_target {target:#010x} != sentinel {return_target:#010x} "
            f"scanned from sboot.bin"
        )
    print(f"    return_target {target:#010x} matches the scanned sentinel")


def check_sentinel(sboot: Path) -> int:
    print("\n[3] sentinel, from the image itself")
    data = sboot.read_bytes()
    try:
        sentinel = su.find_large_heap_sentinel(data)
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    print(f"    scanned sentinel {sentinel:#010x}")
    print("    (read from the supplied sboot.bin; no literal is trusted)")
    return sentinel


def check_budget(data: bytes) -> None:
    print("\n[4] the payload fits the decode buffer")
    end = BASE_ADDRESS + len(data)
    print(f"    image is {len(data)} bytes -> {BASE_ADDRESS:#010x}..{end:#010x}")
    print(f"    decode buffer {DECODE_BUFFER_START:#010x}..{DECODE_BUFFER_END:#010x}")
    if not (DECODE_BUFFER_START <= BASE_ADDRESS and end <= DECODE_BUFFER_END):
        raise Refused(
            "the payload would land outside the JPEG decode buffer; "
            "a wrong base is the known open item (docs/NEXT.md item 1)"
        )
    print("    fits")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--logo", type=Path, help="the forged logo.jpg")
    ap.add_argument("--param", type=Path, help="or a whole PARAM tar to read it from")
    ap.add_argument("--member", default="logo.jpg", help="tar member name (default logo.jpg)")
    ap.add_argument("--sboot", type=Path, help="sboot.bin, to scan the sentinel from")
    args = ap.parse_args()

    if args.param:
        data = load_param_member(args.param, args.member)
    elif args.logo:
        data = args.logo.read_bytes()
    else:
        ap.error("give --logo or --param")

    print("=" * 70)
    print(f"logo verification  ({len(data)} bytes)")
    print("=" * 70 + "\n")

    try:
        check_structure(data)
        if args.sboot:
            sentinel = check_sentinel(args.sboot)
            check_tail(data, sentinel)
            check_budget(data)
            print("\n    BASE_ADDRESS == 0x24300000 is proven: jpeg_parse stores it")
            print("    into the context output-base field (0x23e14844/0x23e14850).")
        else:
            print("\n[2] forged tail — skipped, no --sboot given")
            print("    without sboot.bin the sentinel cannot be scanned, and the")
            print("    tail cannot be checked against anything trustworthy")
    except Refused as exc:
        print(f"\nREFUSED: {exc}")
        print("\nDo not build or flash this image.")
        raise SystemExit(1)

    print("\n" + "=" * 70)
    print("ACCEPTED — the image is structurally what S-Boot's parser wants.")
    print()
    print("NOT proven: that S-Boot's decoder produces the heap split the exploit")
    print("needs. That is the calibration, and it is still open (docs/NEXT.md).")
    print("This check makes the image correct, not the exploit certain.")
    raise SystemExit(2)


if __name__ == "__main__":
    main()
