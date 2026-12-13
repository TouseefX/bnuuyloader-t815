"""S-Boot allocator scanner, parameterised for the SM-T815.

Derived from elkir0/bnuuyloader (SM-T715) and BruninTech/bnuuyloader-t810.
The allocator split code is byte-identical across Exynos 5433 devices; the
values in its literal pool are not, so every device needs its own numbers here.

Verified against BL_T815N0KOS2CTJ3_CL13040262_QB35099354_REV02_user_low_ship.
See docs/FINDINGS.md for how each constant below was established.
"""
from __future__ import annotations

import struct

# The tail of the large-heap split. Byte-identical on N910C, SM-T715, SM-T810, SM-T815.
SPLIT_TAIL_SIGNATURE = bytes.fromhex("10 20 42 e2 02 c0 6c e0 00 c0 83 e5 ee ff ff ea")

# Per-device constants, established mechanically. See docs/FINDINGS.md.
T815_RUNTIME_BASE = 0x23DE2000
T815_HEAP_BASE = 0x24F00000
T815_SENTINEL = 0x23ECD048
T815_SMALL_SENTINEL = 0x23ECD058
T815_MODE_FLAG_BASE = 0x240CC848


def find_large_heap_splits(sboot: bytes) -> list[dict]:
    """Every allocator split the signature finds, with its literal pool decoded."""
    out: list[dict] = []
    start = 0
    while (hit := sboot.find(SPLIT_TAIL_SIGNATURE, start)) != -1:
        start = hit + 1
        literal = hit + len(SPLIT_TAIL_SIGNATURE)
        if literal + 16 > len(sboot):
            continue
        sentinel, heap_base, mode_flag, small = struct.unpack_from("<4I", sboot, literal)
        out.append(
            dict(
                signature_offset=hit,
                literal_offset=literal,
                sentinel=sentinel,
                heap_base=heap_base,
                mode_flag=mode_flag,
                small_sentinel=small,
                valid=(
                    sentinel % 4 == 0
                    and small == sentinel + 16
                    and mode_flag % 4 == 0
                    and 0x23E00000 <= sentinel < 0x24000000
                ),
            )
        )
    return out


def find_large_heap_sentinel(sboot: bytes, expect: int = T815_SENTINEL) -> int:
    """The sentinel the exploit must return into.

    Refuses rather than guessing. The sentinel is a jump target inside S-Boot's
    own heap; a wrong value does not fail loudly, it fails as a hang -- and on
    this device a hang before the hand-back is the brick case.
    """
    splits = find_large_heap_splits(sboot)
    valid = [s for s in splits if s["valid"]]
    if len(valid) != 1:
        raise ValueError(
            f"allocator signature yielded {len(valid)} valid targets "
            f"(found {len(splits)} signature hits); expected exactly one. "
            f"This sboot.bin is not the one this port was written for. Stop and "
            f"re-derive -- do not override."
        )
    split = valid[0]
    if split["heap_base"] != T815_HEAP_BASE:
        raise ValueError(
            f"heap base is {split['heap_base']:#010x}, expected {T815_HEAP_BASE:#010x}. "
            f"Wrong sboot.bin for this port."
        )
    if split["sentinel"] != expect:
        raise ValueError(
            f"sentinel is {split['sentinel']:#010x}, expected {expect:#010x}. "
            f"Wrong sboot.bin for this port."
        )
    return split["sentinel"]
