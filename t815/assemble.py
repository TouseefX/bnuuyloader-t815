#!/usr/bin/env python3
"""assemble.py -- build the PARAM image the loader lives in.

The layout, from SPLASH.md for the wide geometry, and confirmed against the T815
member table:

    the tar member logo.jpg      161,792 bytes
      +0x00000 .. 0x20000        the JPEG (must end before 0x20000)
      +0x20000 .. 0x20100        the false free block the decoder finds
      +0x20100 .. 0x24000        the loader's ARM32 code
      +0x24000 ..                stage 2
    every other member            byte-identical to the stock PARAM image

This tool refuses to write anything unless:

  * the JPEG ends before 0x20000
  * the loader code fits between 0x20100 and 0x24000
  * the rebuilt image keeps every other member byte-identical
  * the image fits the PARAM partition (8 MiB), and the growth is reported

It does **not** claim the result is safe to flash. See docs/PORT.md.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "t815"))

MEMBER_SIZE = 161792
JPEG_LIMIT = 0x20000
FALSE_BLOCK = 0x20000
CODE_OFFSET = 0x20100
STAGE2_OFFSET = 0x24000
LOGO_NAME = "logo.jpg"
PARTITION_BYTES = 0x800000     # p8: 16384 sectors of 512


class Refused(Exception):
    pass


def members(data: bytes) -> list[tuple[str, int, int]]:
    """(name, header offset, data offset, size) for a ustar archive."""
    out = []
    off = 0
    while off + 512 <= len(data):
        hdr = data[off:off + 512]
        if hdr == b"\0" * 512:
            break
        if hdr[257:262] != b"ustar":
            break
        name = hdr[:100].split(b"\0")[0].decode("ascii", "replace")
        size = int(hdr[124:136].split(b"\0")[0].strip() or b"0", 8)
        out.append((name, off, off + 512, size))
        off += 512 + ((size + 511) // 512) * 512
    return out


def tar_header(name: str, size: int) -> bytes:
    h = bytearray(512)
    h[0:len(name)] = name.encode()
    h[100:108] = b"0000644\0"
    h[108:116] = b"0000000\0"
    h[116:124] = b"0000000\0"
    h[124:136] = f"{size:011o}\0".encode()
    h[136:148] = b"00000000000\0"
    h[148:156] = b" " * 8
    h[156:157] = b"0"
    h[257:263] = b"ustar\0"
    h[263:265] = b"00"
    chk = sum(h)
    h[148:156] = f"{chk:06o}\0 ".encode()
    return bytes(h)


def build_wide_jpeg(loader: bytes, art: Path | None, stage2: bytes) -> bytes:
    """The logo.jpg member: JPEG, then the false block, then code, then stage 2."""
    sys.path.insert(0, str(ROOT / "tools"))
    import block_forge

    jpeg = block_forge.build(0, art)   # 0 = trap disabled; see the note below
    if len(jpeg) >= JPEG_LIMIT:
        raise Refused(
            f"the JPEG is {len(jpeg)} bytes and must end before {JPEG_LIMIT:#x}. "
            f"A black background with the tables libjpeg picks is already close to "
            f"the limit; a picture needs the cheaper coefficients upstream describes."
        )

    member = bytearray(MEMBER_SIZE)
    member[0:len(jpeg)] = jpeg

    if CODE_OFFSET + len(loader) > STAGE2_OFFSET:
        raise Refused(f"the loader ({len(loader)} bytes) does not fit before "
                      f"{STAGE2_OFFSET:#x}")
    member[CODE_OFFSET:CODE_OFFSET + len(loader)] = loader

    if stage2:
        if STAGE2_OFFSET + len(stage2) > MEMBER_SIZE:
            raise Refused(f"stage 2 ({len(stage2)} bytes) does not fit in the member")
        member[STAGE2_OFFSET:STAGE2_OFFSET + len(stage2)] = stage2

    # The false free block. Measured against malloc_core: of every possible header,
    # only a ZEROED one is safe. size 0 makes malloc_core skip the walk entirely and
    # return 0, which jpeg_parse handles ("no allocation"), so a zeroed block can
    # never steer the decoder into unmapped memory. A non-zero one -- 0x42424242,
    # 0x4E4342E2, anything -- is followed and faults. See docs/VERDICT.md.
    member[FALSE_BLOCK:FALSE_BLOCK + 16] = bytes(16)

    return bytes(member)


def check_trap(observed: bytes) -> list[str]:
    """Refuse a decoded heap head that malloc_core would follow into nothing.

    This is the gate that was missing when `dist/param.bin` was built with a trap
    that decoded to `size 0x42434EE2 free 0x42424242 next 0x42424242` -- a header
    malloc_core would chase to 0x23232323 and hang on. A repeated-byte header is
    the signature of a uniform-colour trap, and it can never be valid: a real block
    needs `size <= 0x1FFFF0` AND `next` to be a mapped pointer, and one repeated
    byte cannot be both.

    Returns a list of complaints; empty means the header is at least plausible.
    """
    if len(observed) < 16:
        return [f"only {len(observed)} bytes of header"]
    size_w, free_b = struct.unpack("<IB", observed[:5])
    nxt, prv = struct.unpack("<II", observed[8:16])
    problems = []

    if len(set(observed[:12])) == 1:
        problems.append(
            f"the first 12 bytes are all {observed[0]:#04x}: a uniform-colour trap. "
            f"A real block needs size <= 0x1FFFF0 and next to be a pointer, and one "
            f"repeated byte cannot be both.")
    if not 0 < size_w <= 0x1FFFF0:
        problems.append(f"size {size_w:#x} is outside 1..0x1FFFF0")
    if free_b == 0:
        problems.append("free is 0, so malloc_core will skip this block")
    if not (0x23E00000 <= nxt < 0x25100000):
        problems.append(f"next {nxt:#010x} is not in S-Boot's RAM, so walking the "
                        f"free list from it would fault")
    return problems


def splice(stock: bytes, member: bytes) -> bytes:
    """Replace logo.jpg and keep every other member byte-identical."""
    parts = members(stock)
    names = [p[0] for p in parts]
    if LOGO_NAME not in names:
        raise Refused(f"the stock PARAM has no {LOGO_NAME} member")

    out = bytearray()
    for name, _hdr, data_off, size in parts:
        if name == LOGO_NAME:
            out += tar_header(name, len(member))
            out += member
            out += b"\0" * ((-len(member)) % 512)
        else:
            end = data_off + ((size + 511) // 512) * 512
            out += stock[_hdr:end]
    return bytes(out)


def verify(stock: bytes, built: bytes, loader: bytes) -> list[str]:
    notes = []
    sm = {n: (d, s) for n, _h, d, s in members(stock)}
    bm = {n: (d, s) for n, _h, d, s in members(built)}

    if set(sm) != set(bm):
        raise Refused("the member list changed")
    notes.append(f"ok: {len(bm)} members, same names as stock")

    for name in sm:
        if name == LOGO_NAME:
            continue
        sd, ssize = sm[name]
        bd, bsize = bm[name]
        if ssize != bsize:
            raise Refused(f"{name} changed size: {ssize} -> {bsize}")
        if stock[sd:sd + ssize] != built[bd:bd + bsize]:
            raise Refused(f"{name} is not byte-identical")
    notes.append(f"ok: every member except {LOGO_NAME} is byte-identical")

    ld, lsize = bm[LOGO_NAME]
    if lsize != MEMBER_SIZE:
        raise Refused(f"{LOGO_NAME} is {lsize} bytes, expected {MEMBER_SIZE}")

    hdr = built[ld:ld + 4]
    if hdr[:2] != b"\xff\xd8":
        raise Refused(f"{LOGO_NAME} does not start with a JPEG SOI")

    found = built[ld + CODE_OFFSET:ld + CODE_OFFSET + len(loader)]
    if found != loader:
        raise Refused("the loader is not where it should be")
    notes.append(f"ok: the loader is at member offset {CODE_OFFSET:#x} "
                 f"({len(loader)} bytes)")

    jpeg_end = built.find(b"\xff\xd9", ld, ld + JPEG_LIMIT)
    if jpeg_end < 0:
        raise Refused(f"no JPEG EOI before {JPEG_LIMIT:#x}")
    notes.append(f"ok: the JPEG ends at member offset {jpeg_end + 2 - ld:#x}, "
                 f"before {JPEG_LIMIT:#x}")

    # The firmware image is 1,157,120 bytes but the partition is 8 MiB (16384
    # sectors). The wide logo member is 161,792 bytes against the stock 92,426, so
    # the archive necessarily grows by 69,120 and still fits easily. Refusing growth
    # outright was wrong; refusing past the partition is right.
    if len(built) > PARTITION_BYTES:
        raise Refused(f"the image is {len(built)} bytes, past the {PARTITION_BYTES} "
                      f"byte PARAM partition")
    growth = len(built) - len(stock)
    notes.append(f"ok: {len(built)} bytes, {growth:+d} against the stock image, "
                 f"{PARTITION_BYTES - len(built)} inside the partition")
    return notes


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stock", type=Path, required=True, help="the stock param.bin")
    ap.add_argument("--stage2", type=Path, default=None, help="optional stage 2 blob")
    ap.add_argument("--art", type=Path, default=None, help="optional picture")
    ap.add_argument("--mode", choices=["probe", "loader"], default="probe",
                    help="probe: trap disabled, nothing can execute (safe to write). "
                         "loader: trap enabled -- currently refused, the trap is unsolved.")
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    args = ap.parse_args()

    from loader import EXPECTED as loader

    # A trap whose decoded header malloc_core cannot use is not a loader, it is a
    # hang. The gate below was added after dist/param.bin was built without it.

    stock = args.stock.read_bytes()
    stage2 = args.stage2.read_bytes() if args.stage2 else b""

    if args.mode == "loader":
        print("REFUSED: the loader mode needs a trap header that is simultaneously "
              "a valid size, free, and a mapped next pointer. No uniform colour can "
              "produce one (docs/VERDICT.md, swept all 256 values), and per-byte "
              "control does not survive the DCT round trip. Build --mode probe.",
              file=sys.stderr)
        raise SystemExit(1)

    try:
        member = build_wide_jpeg(loader, args.art, stage2)
        built = splice(stock, member)
        notes = verify(stock, built, loader)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        raise SystemExit(1)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "param.bin").write_bytes(built)
    (args.out / "logo.jpg").write_bytes(member)

    manifest = {
        "image": "param.bin",
        "bytes": len(built),
        "sha256": hashlib.sha256(built).hexdigest(),
        "logo_member_bytes": MEMBER_SIZE,
        "loader_offset": CODE_OFFSET,
        "loader_bytes": len(loader),
        "loader_sha256": hashlib.sha256(loader).hexdigest(),
        "stage2_offset": STAGE2_OFFSET,
        "stage2_bytes": len(stage2),
        "stock_sha256": hashlib.sha256(stock).hexdigest(),
        "mode": args.mode,
        "loader_reachable": args.mode == "loader",
        "handback_verified": False,
        "warning": (
            "NOT VERIFIED FOR FLASHING. boot() cannot be exercised outside a booted "
            "S-Boot; see docs/PORT.md. calibrate.py does not pass for this image."
        ),
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    for n in notes:
        print(f"  {n}")
    print(f"\nwrote {args.out}/param.bin ({len(built)} bytes)")
    print(f"  sha256 {manifest['sha256']}")
    print("\nNOT VERIFIED FOR FLASHING -- hand-back has never been exercised.")


if __name__ == "__main__":
    main()
