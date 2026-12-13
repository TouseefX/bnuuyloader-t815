#!/usr/bin/env python3
"""calibrate.py -- the calibration criterion, as a check rather than a guess.

Upstream's build script describes what a logo must satisfy before it is accepted:

    "the logo decoded by S-Boot's own decoder in the emulator must leave the heap
     head the loader is forged for and write nothing past the last row"

This module turns that sentence into three tests that can be run, and refuses when
any of them is unmet:

  1. it decodes      -- image_decode returns, no fault
  2. it fits         -- no write reaches past the end of the last row
  3. the heap head   -- the allocator sentinel and its head-size are exactly the
                        values the loader was forged against

A stock logo passes 1 and 3 and has copious slack in 2, which is why it is safe and
useless. A forged logo keeps 1 and 2 and replaces 3, because the loader needs the
heap in a known position to place its structures.

## Why the check is strict

Every failure mode here is silent. A logo that decodes wrongly still shows a
picture; a logo that overruns by a little still boots; a logo with the wrong heap
head hangs before it can hand back, and then nothing in BOOT can run. So the checks
demand exact values rather than tolerances.

Usage:
    python3 t815/calibrate.py --image logo.jpg
    python3 t815/calibrate.py --image logo.jpg --expect-head 0x23ecd048:0x1ffff0
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from full_decode import (  # noqa: E402
    build, IMAGE_DECODE, FILE_BUF, DECODE_BASE, SP_MALLOC, LARGE_SENTINEL,
    LARGE_BASE, SBOOT_BASE,
)
from unicorn import UcError, UC_HOOK_MEM_WRITE, UC_HOOK_MEM_UNMAPPED  # noqa: E402
from unicorn.arm_const import (  # noqa: E402
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP,
)

STRIDE = 0x1200
WIDTH, HEIGHT = 1536, 2048
LAST_ROW_END = DECODE_BASE + STRIDE * HEIGHT        # 0x24F00000
SMALL_SENTINEL = 0x23ECD058

# The three PCs that write the decoded rows (R, G, B). Only these count as
# "the decoder writing the image"; everything else in 0x24300000.. is either the
# allocator or a video buffer, and counting those is how a false alarm is born.
BLIT_PCS = (0x23E339A0, 0x23E339B4, 0x23E339C8)


def probe(sboot: bytes, image: bytes, sp_malloc: int = 1) -> dict:
    """Run the real decoder on the image and report what it did."""
    uc = build(sboot)
    uc.mem_write(FILE_BUF, image)
    uc.mem_write(SP_MALLOC, bytes([sp_malloc & 0xFF]))

    peak = {"high": 0, "n": 0, "overruns": 0}

    def on_write(u, access, address, size, value, user):
        if u.reg_read(UC_ARM_REG_PC) not in BLIT_PCS:
            return True
        peak["n"] += 1
        end = address + size
        if end > peak["high"]:
            peak["high"] = end
        if end > LAST_ROW_END:
            peak["overruns"] += 1
        return True

    uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=DECODE_BASE,
                end=LARGE_BASE + 0x200000)

    faults = []

    def on_unmapped(u, access, address, size, value, user):
        faults.append((u.reg_read(UC_ARM_REG_PC), address))
        return False

    uc.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)

    sp = 0x24168000
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_R0, 0x67000000)
    uc.reg_write(UC_ARM_REG_R1, WIDTH)
    uc.reg_write(UC_ARM_REG_R2, HEIGHT)
    uc.reg_write(UC_ARM_REG_R3, 0)
    uc.mem_write(sp, struct.pack("<II", FILE_BUF, len(image)))
    uc.reg_write(UC_ARM_REG_LR, 0x23FFFFF0)

    status = "returned"
    try:
        uc.emu_start(IMAGE_DECODE, 0x23FFFFF0, count=400000000)
        r0 = uc.reg_read(UC_ARM_REG_R0)
    except UcError as exc:
        status = "stopped"
        r0 = None

    def u32(addr: int) -> int:
        return struct.unpack("<I", uc.mem_read(addr, 4))[0]

    return {
        "status": status,
        "r0": r0,
        "faults": faults,
        "writes": peak["n"],
        "high": peak["high"],
        "overruns": peak["overruns"],
        "heap_head": LARGE_SENTINEL,
        "heap_size": u32(LARGE_SENTINEL + 0x24),
        "heap_next": u32(LARGE_SENTINEL + 0x18),
        "heap_prev": u32(LARGE_SENTINEL + 0x1C),
        "small_next": u32(SMALL_SENTINEL + 0x18),
        "context": struct.unpack("<8I", uc.mem_read(0x240CD03C, 0x20)),
    }


def judge(report: dict, expect_head: tuple[int, int] | None = None) -> tuple[bool, list[str]]:
    notes = []
    ok = True

    if report["status"] != "returned" or report["faults"]:
        ok = False
        pc, addr = report["faults"][0] if report["faults"] else (0, 0)
        notes.append(f"REFUSED 1/3: the decoder did not run cleanly "
                     f"(status {report['status']}, fault pc={pc:#010x} addr={addr:#010x})")
    else:
        notes.append("ok 1/3: decodes cleanly, no fault")

    high = report["high"]
    if report["overruns"]:
        ok = False
        notes.append(f"REFUSED 2/3: the blit wrote to {high:#010x}, "
                     f"{high - LAST_ROW_END:#x} past the last row at {LAST_ROW_END:#010x} "
                     f"({report['overruns']} blit writes beyond it)")
    else:
        notes.append(f"ok 2/3: the blit stays inside, highest pixel write {high:#010x}, "
                     f"{LAST_ROW_END - high:#x} short of the last row")

    head = (report["heap_head"], report["heap_size"])
    if expect_head is None:
        notes.append(f"3/3 unset: heap head is {head[0]:#010x}:{head[1]:#x}; "
                     f"pass --expect-head to check it against a forged value")
    elif head != expect_head:
        ok = False
        notes.append(f"REFUSED 3/3: heap head is {head[0]:#010x}:{head[1]:#x}, "
                     f"the loader was forged for {expect_head[0]:#010x}:{expect_head[1]:#x}")
    else:
        notes.append(f"ok 3/3: heap head is exactly {head[0]:#010x}:{head[1]:#x}")

    return ok, notes


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sboot", type=Path, default=Path("/home/user/sboot/x/sboot.bin"))
    ap.add_argument("--image", required=True, type=Path)
    ap.add_argument("--sp", type=int, default=1)
    ap.add_argument("--expect-head", default=None,
                    help="SENTINEL:SIZE, e.g. 0x23ecd048:0x1ffff0")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    expect = None
    if args.expect_head:
        s, _, z = args.expect_head.partition(":")
        expect = (int(s, 0), int(z, 0))

    report = probe(args.sboot.read_bytes(), args.image.read_bytes(), args.sp)
    ok, notes = judge(report, expect)

    print(f"{args.image.name}")
    for n in notes:
        print(f"  {n}")
    if args.verbose:
        print(f"  context at 0x240CD03C: "
              + " ".join(f"{v:#x}" for v in report["context"]))
        print(f"  small sentinel next: {report['small_next']:#010x}")
        print(f"  writes counted: {report['writes']}")

    if ok and expect is not None:
        print("\nCALIBRATED -- all three checks met")
        raise SystemExit(0)
    if ok:
        print("\nSAFE BUT UNCALIBRATED -- pass --expect-head to close the third check")
        raise SystemExit(2)
    print("\nREFUSED")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
