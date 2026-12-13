#!/usr/bin/env python3
"""full_decode.py -- run S-Boot's real image_decode with its real allocator.

The allocator is not modelled here: `malloc_core 0x23E070A8` and `free 0x23E07224`
contain no `blx`, so Unicorn can execute them directly. Every earlier attempt
interposed a stub or a Python reimplementation and got the addresses wrong.

What this settles
-----------------
`malloc_core` picks between two arenas from a flag byte at `0x240CD06C`:

    flag != 0 -> the large arena, sentinel 0x23ECD048, base 0x24F00000
    flag == 0 -> the small arena, sentinel 0x23ECD058, base 0x240CC848

`image_decode` calls `0x23E070A8` directly and never sets the flag, so which arena
the logo decoder draws from is decided by boot code long before the logo is drawn.
`SP_MALLOC=1` is what the boot path leaves behind when it wants the main heap.

Usage
-----
    python3 tools/full_decode.py --image logo.jpg [--sp 1] [--writes]

The `--writes` flag reports the highest address written and whether any write
landed on the large arena's block header, which is the question a calibration
turns on.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP,
)

SBOOT_BASE = 0x23DE2000
IMAGE_DECODE = 0x23E14920
MALLOC_CORE = 0x23E070A8
FREE = 0x23E07224
SP_MALLOC = 0x240CD06C
LARGE_SENTINEL = 0x23ECD048
LARGE_BASE = 0x24F00000
DECODE_BASE = 0x24300000
DECODE_SIZE = 0xC00000
FILE_BUF = 0x24200000

# Contiguous and non-overlapping. A silent UC_ERR_MAP once cost three wrong
# conclusions, so the map is built from this table and nothing is swallowed.
REGIONS = (
    (SBOOT_BASE, 0x1D2000),      # the image itself
    (0x24000000, 0x100000),      # bss / small-arena region
    (0x24100000, 0x200000),      # S-Boot's persistent structures
    (DECODE_BASE, DECODE_SIZE),  # the JPEG decode buffer
    (0x24F00000, 0x200000),      # the large arena
    (0x10000000, 0x2000000),     # SRAM / peripherals
    (0x13400000, 0xC00000),      # DECON
    (0x14C00000, 0x200000),      # UART
    # The framebuffer, with room on both sides. The pixel writer at 0x23E13E1C
    # indexes fb + (width*(height-1-y) + x)*4 using the DECLARED width, so an image
    # wider than the panel writes below the base as well as above it: a 2048-wide
    # row put its first pixel at 0x66FFF800. Upstream says the real write is not
    # clipped, so the harness must cover where it actually lands.
    (0x66000000, 0x3000000),     # framebuffer +/- 24 MiB
)


def build(sboot: bytes):
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base, size in REGIONS:
        uc.mem_map(base, size)
    uc.mem_write(SBOOT_BASE, sboot)

    # A driver vtable so the flash/erase dispatcher at 0x23E045C8 does not fault
    # with a NULL callback. It returns 0; it is not part of the decode.
    stub = 0x240D3000
    uc.mem_write(stub, struct.pack("<II", 0xE3A00000, 0xE12FFF1E))   # mov r0,#0 ; bx lr
    vtable = 0x240D2100
    uc.mem_write(vtable, struct.pack("<64I", *([stub] * 64)))
    obj = 0x240D2000
    uc.mem_write(obj, struct.pack("<I", vtable))
    for cell in (0x23ECD034, 0x23ECD038):
        uc.mem_write(cell, struct.pack("<I", obj))
    return uc


def decode(sboot: bytes, image: bytes, sp_malloc: int = 1, watch: bool = False):
    uc = build(sboot)
    uc.mem_write(FILE_BUF, image)
    uc.mem_write(SP_MALLOC, bytes([sp_malloc & 0xFF]))

    stats = {"writes": 0, "high": 0, "on_header": 0, "arena_writes": 0}
    if watch:
        def on_write(u, access, address, size, value, user):
            if DECODE_BASE <= address < LARGE_BASE + 0x200000:
                stats["writes"] += 1
                end = address + size
                if end > stats["high"]:
                    stats["high"] = end
                if address <= LARGE_BASE < end:
                    stats["on_header"] += 1
                if address >= LARGE_BASE:
                    stats["arena_writes"] += 1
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
    # scr_draw_image loads r0..r3 from a 16-byte struct, then passes the file
    # length and buffer on the stack (0x23E07BD0..0x23E07BD8).
    uc.reg_write(UC_ARM_REG_R0, 0x67000000)   # destination
    uc.reg_write(UC_ARM_REG_R1, 1536)
    uc.reg_write(UC_ARM_REG_R2, 2048)
    uc.reg_write(UC_ARM_REG_R3, 0)
    uc.mem_write(sp, struct.pack("<II", FILE_BUF, len(image)))
    uc.reg_write(UC_ARM_REG_LR, 0x23FFFFF0)

    status = "returned"
    r0 = None
    try:
        uc.emu_start(IMAGE_DECODE, 0x23FFFFF0, count=400000000)
        r0 = uc.reg_read(UC_ARM_REG_R0)
    except UcError:
        status = "stopped"

    return uc, status, r0, faults, stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sboot", type=Path, default=Path("/home/user/sboot/x/sboot.bin"))
    ap.add_argument("--image", required=True, type=Path)
    ap.add_argument("--sp", type=int, default=1,
                    help="the SP_MALLOC flag: 1 = large arena, 0 = small")
    ap.add_argument("--writes", action="store_true",
                    help="report write extent and whether the arena header was hit")
    ap.add_argument("--out", type=Path, default=None, help="write the decoded RGB here")
    args = ap.parse_args()

    sboot = args.sboot.read_bytes()
    image = args.image.read_bytes()
    uc, status, r0, faults, stats = decode(sboot, image, args.sp, args.writes)

    print(f"{args.image.name}: {status}"
          + (f", r0={r0:#x}" if r0 is not None else "")
          + f", faults={len(faults)}")
    if faults:
        print(f"  first fault pc={faults[0][0]:#010x} addr={faults[0][1]:#010x}")
    if args.writes:
        px = stats["writes"] // 3
        print(f"  writes {stats['writes']}, high {stats['high']:#010x}, "
              f"pixels {px} of {1536*2048} ({px/(1536*2048)*100:.1f}%)")
        print(f"  writes into the large arena: {stats['arena_writes']}, "
              f"hitting its block header: {stats['on_header']}")
        print(f"  spare after the last row: "
              f"{stats['high'] - (DECODE_BASE + 0x1200 * 2048):+#x}")
    if args.out:
        args.out.write_bytes(bytes(uc.mem_read(DECODE_BASE, 1536 * 2048 * 3)))
        print(f"  decoded pixels -> {args.out}")


if __name__ == "__main__":
    main()
