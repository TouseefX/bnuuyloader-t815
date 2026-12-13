#!/usr/bin/env python3
"""loader.py -- the ARM32 code the forged logo carries, assembled with keystone.

The loader runs on the row that overflowed the decode buffer: row 2048 lands on the
DRAM arena's first block header at `0x24F00000`, the decoder treats the 16 bytes it
finds there as a free block, and the next allocation lands inside the logo. From
there the logo's own bytes are code.

## What this code does, and what it deliberately does not

It sets a known stack, calls `boot` (`0x23E069C4`), and if `boot` ever returns it
retries a bounded number of times and then stops. It does **not** claim to hand back
successfully -- see `docs/PORT.md`: `boot()` needs boot-stage state that no emulator
reproduces, and it jumps to `0x00000000` here. The retry loop exists so that a future
failure is a stop rather than a silent spin, which is easier to see on a panel.

## Offsets, from the T810 layout that `SPLASH.md` confirms for the wide geometry

    the JPEG must end before     0x20000
    the false free block         0x20000
    the loader's ARM32 code      0x20100
    stage 2                      0x24000
    the tar member               161,792 bytes

Usage:
    python3 t815/loader.py --out loader.bin
    python3 t815/loader.py --check
"""
from __future__ import annotations

import argparse
from pathlib import Path

FALSE_BLOCK_OFFSET = 0x20000
CODE_OFFSET = 0x20100
STAGE2_OFFSET = 0x24000
MEMBER_SIZE = 161792
JPEG_LIMIT = 0x20000

# Assembled with keystone, ARM mode, A32. Kept as source so it can be re-assembled
# and diffed rather than trusted as a blob.
#
# The call goes through `blx r5` with the target in a literal, not `bl 0x23E069C4`:
# `bl` with an absolute target assembles to a PC-relative offset from the assembly
# address, so at load address 0 it produced `bl 0xFFE069C4` and would have branched
# ~16 MB away at the real load address. A literal is position-independent, and the
# disassembler confirmed it at both 0 and 0x24329580.
SOURCE = """
    ldr sp, =0x24168000        @ a known stack; the decode used ~2 KiB from here
    ldr r4, =0                 @ attempt counter
    ldr r5, =0x23E069C4        @ boot()
retry:
    blx r5
    add r4, r4, #1
    cmp r4, #3
    blt retry                  @ three tries, then stop
hang:
    b   hang                   @ a stop, not a silent spin through unmapped code
"""

# keystone's output for SOURCE, verified literal by literal:
#   +0x20 -> 0x24168000 (the stack), +0x24 -> 0, +0x28 -> 0x23E069C4 (boot).
# Regenerate with `python3 t815/loader.py --check`.
EXPECTED = bytes.fromhex(
    "18d09fe518409fe518509fe535ff2fe1014084e2030054e3fbffffba"
    "feffffea0080162400000000c469e023"
)


def assemble() -> bytes:
    try:
        import keystone
    except ImportError:  # pragma: no cover - keystone is optional at runtime
        raise SystemExit(
            "keystone is not installed. `pip install keystone-engine`, or use the "
            "committed bytes in EXPECTED."
        )
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM)
    encoded, _count = ks.asm(SOURCE)
    return bytes(encoded)


def check() -> None:
    try:
        got = assemble()
    except SystemExit as exc:
        print(f"  cannot reassemble: {exc}")
        got = None
    if got is None:
        print(f"  committed bytes: {EXPECTED.hex()} ({len(EXPECTED)} bytes)")
        return
    if got == EXPECTED:
        print(f"  ok: keystone reproduces the committed bytes ({len(got)} bytes)")
    else:
        raise SystemExit(
            f"FAIL: keystone gives {got.hex()}\n      committed is {EXPECTED.hex()}"
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=None, help="write the assembled code")
    ap.add_argument("--check", action="store_true", help="verify the committed bytes")
    args = ap.parse_args()

    if args.check:
        check()
    if args.out:
        args.out.write_bytes(EXPECTED)
        print(f"wrote {args.out} ({len(EXPECTED)} bytes)")
    if not args.check and not args.out:
        print(f"loader: {len(EXPECTED)} bytes at member offset {CODE_OFFSET:#x}")
        print(f"  must fit before stage 2 at {STAGE2_OFFSET:#x} "
              f"-> {STAGE2_OFFSET - CODE_OFFSET} bytes available")


if __name__ == "__main__":
    main()
