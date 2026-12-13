#!/usr/bin/env python3
"""anchors.py -- find S-Boot functions by the string literals they reference.

Why this works: an ARM32 `ldr rX, [pc, #imm]` loads a literal from the pool
near the function. If that literal is the address of a known string, the
function containing that instruction is the one that uses the string. That is
a fact read out of the instruction stream, not a guess.

This replaces "copy the T810 address table", which is unsafe -- the T815 is a
different compile and the deltas scatter from -0x1CC to +0xC4 (FINDINGS.md §2).

Implementation note: this does NOT use a linear disassembly sweep. It scans for
literal *words* matching a known address, then works backwards for the exact
`ldr Rt,[pc,#imm]` encoding that can reference it. `ldr` has imm <= 4095, so the
search window is tiny, and the encoding check is arithmetic -- it cannot drift
out of alignment the way a linear sweep can.

    ldr Rt,[pc,#imm]  ==  0xE59F0000 | (Rt << 12) | imm

Usage:
    python3 tools/anchors.py path/to/sboot.bin
"""
from __future__ import annotations

import argparse
import bisect
import re
import struct
import sys

RUNTIME_BASE = 0x23DE2000

ANCHOR_STRINGS = [
    "androidboot.bootloader=",
    "androidboot.selinux=",
    "androidboot.boot_salescode=",
    "androidboot.force_normal_boot=",
    "pit_update_bootloader_ota",
    "s5p_reset_reboot_mode",
    "s5p_check_reboot_mode",
    "eMMC Checksum is failed.",
    "eMMC_write_callback",
    "emmc_rpmb_open",
    "boot_exynos",
    "smp_boot",
    "init_param_part",
    "save_param_file",
    "#read_param_file",
    "Invalid progressive parameters",
    "Failed to create temporary file",
    "Read from EMS failed",
    "Write to EMS failed",
    "PARAM",
]

LDR_PC_BASE = 0xE59F0000
LDR_PC_MASK = 0xFFFFF000
IMM_MAX = 0xFFFF  # generous ceiling; the ARM field is imm12 but keep it safe


def find_strings(data: bytes) -> dict[int, bytes]:
    """Every NUL-terminated printable string, keyed by file offset."""
    return {m.start(): m.group()[:-1] for m in re.finditer(rb"[\x20-\x7e]{4,}\x00", data)}


def find_function_starts(data: bytes) -> list[int]:
    """ARM32 function entries: `push {..., lr}` == 0xe92d4xxx."""
    starts: list[int] = []
    i = 0
    while True:
        j = data.find(b"\x2d\xe9", i)
        if j == -1:
            break
        i = j + 2
        s = j - 2
        if s < 0:
            continue
        w = struct.unpack_from("<I", data, s)[0]
        if (w & 0xFFFF0000) == 0xE92D0000 and (w & 0x4000):
            starts.append(s)
    return sorted(set(starts))


def find_literal_refs(data: bytes, target_rt: int) -> list[tuple[int, int]]:
    """Every instruction that loads `target_rt` from its literal pool.

    Returns (instruction_file_offset, literal_file_offset) pairs.
    """
    refs: list[tuple[int, int]] = []
    needle = struct.pack("<I", target_rt)
    start = 0
    while (pool := data.find(needle, start)) != -1:
        start = pool + 1
        # The referencing ldr sits at I with I + 8 + imm == pool_addr.
        # imm is 0..4095 and 4-byte aligned, and I is 4-byte aligned.
        for imm in range(0, 4096, 4):
            ins_off = pool - 8 - imm
            if ins_off < 0 or ins_off % 4:
                continue
            if ins_off + 4 > len(data):
                continue
            w = struct.unpack_from("<I", data, ins_off)[0]
            # ldr Rt,[pc,#imm] = 0xE59F0000 | (Rt<<12) | imm
            # bits 19-16 are Rt, bit field 15-12 is zero for this form.
            if (w & 0xFFFF0000) == 0xE59F0000 and (w & 0xF000) == 0 and (w & 0xFFF) == imm:
                refs.append((ins_off, pool))
    return refs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sboot")
    args = ap.parse_args()

    data = open(args.sboot, "rb").read()
    print(f"sboot.bin: {len(data)} bytes, runtime base {RUNTIME_BASE:#010x}\n")

    strings = find_strings(data)
    starts = find_function_starts(data)
    print(f"{len(strings)} printable strings, {len(starts)} function entries\n")

    print("== 1. anchor strings ==\n")
    anchors: list[tuple[str, int]] = []
    for want in ANCHOR_STRINGS:
        wb = want.encode()
        hit = next((off for off, s in strings.items() if wb in s), None)
        if hit is None:
            print(f"  MISS  {want!r}")
            continue
        anchors.append((want, hit))
        print(f"  ok    {want!r:36} rt {RUNTIME_BASE+hit:#010x}")

    if not anchors:
        print("\nno anchors found -- wrong image?", file=sys.stderr)
        raise SystemExit(1)

    print("\n== 2. code that references them ==\n")
    by_func: dict[int, list[tuple[str, int]]] = {}
    unreferenced: list[str] = []
    for want, soff in anchors:
        rt = RUNTIME_BASE + soff
        refs = find_literal_refs(data, rt)
        if not refs:
            unreferenced.append(want)
            continue
        for ins_off, pool_off in refs:
            k = bisect.bisect_right(starts, ins_off)
            if not k:
                continue
            fn = starts[k - 1]
            by_func.setdefault(fn, []).append((want, ins_off))
            print(f"  {want!r}")
            print(f"    string      rt {rt:#010x}")
            print(f"    literal     file {pool_off:#08x}  rt {RUNTIME_BASE+pool_off:#010x}")
            print(f"    ldr at      file {ins_off:#08x}  rt {RUNTIME_BASE+ins_off:#010x}")
            print(f"    function    rt {RUNTIME_BASE+fn:#010x}  (file {fn:#08x}, +{ins_off-fn:#x})")
            print()

    if unreferenced:
        print("  not referenced by any ldr-pc (may be referenced via a"
              " register-computed or add-based address):")
        for w in unreferenced:
            print(f"    - {w!r}")
        print()

    print("== 3. anchored function map ==\n")
    for fn in sorted(by_func):
        names = sorted({w for w, _ in by_func[fn]})
        label = names[0] if len(names) == 1 else " | ".join(names[:2])
        print(f"  {RUNTIME_BASE+fn:#010x}  (file {fn:#08x})  <- {label}")

    print(f"\n{len(by_func)} distinct functions anchored by string reference.")
    if by_func:
        print("\nThese addresses are DERIVED for T815. They are not T810's.")
        print("Next: propagate through `bl` targets, then validate in Unicorn.")


if __name__ == "__main__":
    main()
