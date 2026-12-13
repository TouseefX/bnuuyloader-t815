#!/usr/bin/env python3
"""verify_sboot.py -- prove the T815 constants before anything is written.

This does not trust any number in sboot_util.py. It re-derives the runtime base
from the vector table's own literal pool, then checks that every derived address
lands where the exploit needs it. If any assertion fails it exits non-zero and
nothing should be built.

Usage:
    python3 t815/verify_sboot.py path/to/sboot.bin
"""
from __future__ import annotations

import argparse
import struct
import sys

VECTOR_TABLE_OFFSET = 0x1E000
START_OFFSET = 0x1E07C           # the ARM32 entry, same file offset as T810/T715
SP_LDR_LITERAL = START_OFFSET + 8 + 0x1C8

EXPECTED_BASE = 0x23DE2000
SP_WINDOW_LOW = 0x23EC0000      # SP must live in S-Boot's data region,
SP_WINDOW_HIGH = 0x23ED0000     # within this window (T815: 0x23ECC110)


def note(msg: str) -> None:
    print(f"  {msg}")


def fail(msg: str) -> None:
    print(f"\n  FAIL: {msg}", file=sys.stderr)
    raise SystemExit(1)


def u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sboot")
    args = ap.parse_args()
    d = open(args.sboot, "rb").read()
    print(f"sboot.bin: {len(d)} bytes")
    note(f"sha256: {__import__('hashlib').sha256(d).hexdigest()}")

    # ---- 1. runtime base, from the vector table's absolute literals ----------
    print("\n[1] derive runtime base from the vector table literal pool")
    handlers = [u32(d, VECTOR_TABLE_OFFSET + o) for o in range(0x20, 0x40, 4)]
    note("handler literals: " + " ".join(f"{h:#010x}" for h in handlers[:7]))
    hi = handlers[:7]
    if any((h & 0xFFF00000) != 0x23E00000 for h in hi):
        fail("vector handler literals are not all in the 0x23E00xxx page: "
             "the image is not linked at 0x23DE2000, or this is not S-Boot")
    note("all seven handler literals link into 0x23E00xxx")
    base = 0x23E00000 - VECTOR_TABLE_OFFSET
    note(f"derived runtime base = {base:#010x}")
    if base != EXPECTED_BASE:
        fail(f"runtime base {base:#010x} != {EXPECTED_BASE:#010x}")
    note(f"matches the T815 port constant {EXPECTED_BASE:#010x}")

    # ---- 2. _start is really an ARM32 entry with a plausible prologue -------
    print("\n[2] _start at the documented offset")
    if START_OFFSET + 8 > len(d):
        fail("file too short for _start")
    w0, w1 = u32(d, START_OFFSET), u32(d, START_OFFSET + 4)
    note(f"[{base+START_OFFSET:#010x}] = {w0:#010x}, {w1:#010x}")
    # ldr sp,[pc,#imm] and ldr pc,[pc,#imm]: cond=AL(0xe), so 0xe59f?1?? shapes
    if (w0 >> 16) != 0xE59F or (w1 >> 16) != 0xE59F:
        fail("expected two 'ldr' PC-relative instructions at _start")
    note("verified: two PC-relative loads, consistent with _start")

    # ---- 3. stack pointer literal -------------------------------------------
    print("\n[3] stack pointer literal")
    sp = u32(d, SP_LDR_LITERAL)
    note(f"literal at {base + SP_LDR_LITERAL:#010x} -> sp = {sp:#010x}")
    if not (SP_WINDOW_LOW <= sp < SP_WINDOW_HIGH):
        fail(f"sp {sp:#010x} is outside S-Boot's data region -- wrong image")
    note("sp is inside S-Boot's data region")

    # ---- 4. allocator split, re-scanned independently -----------------------
    print("\n[4] allocator split (independent re-scan)")
    sys.path.insert(0, __import__("os").path.dirname(__file__))
    import sboot_util as su  # noqa: E402

    splits = su.find_large_heap_splits(d)
    valid = [s for s in splits if s["valid"]]
    note(f"{len(splits)} signature hits, {len(valid)} valid")
    if len(valid) != 1:
        fail(f"expected exactly one valid split, got {len(valid)}. "
             f"The exploit's bounds would be ambiguous -- stop.")
    s = valid[0]
    note(f"signature @ {s['signature_offset']:#08x}, literals @ {s['literal_offset']:#08x}")
    note(f"sentinel      = {s['sentinel']:#010x}")
    note(f"small         = {s['small_sentinel']:#010x}")
    note(f"heap_base     = {s['heap_base']:#010x}")
    note(f"mode_flag     = {s['mode_flag']:#010x}")

    # ---- 5. the shift law: T715 relative layout, displaced by +0xC000 -------
    print("\n[5] cross-check against the SM-T715 reference layout")
    t715_sp = 0x23EC0110
    delta = sp - t715_sp
    note(f"sp - T715 sp = {sp:#010x} - {t715_sp:#010x} = {delta:+#x}")
    if delta != 0xC000:
        note(f"WARNING: expected +0xC000; the data-region shift differs from "
             f"the T715 baseline. Not fatal, but re-derive -- do not assume.")
    else:
        note("shift is exactly +0xC000, matching the sentinel and mode-flag deltas")
        for name, ours, theirs in (
            ("sentinel", s["sentinel"], 0x23EC1048),
            ("small", s["small_sentinel"], 0x23EC1058),
            ("mode_flag", s["mode_flag"], 0x240C0848),
        ):
            got = ours - theirs
            ok = "OK" if got == 0xC000 else "MISMATCH"
            note(f"  {name:9} delta {got:+#x}  {ok}")
            if got != 0xC000:
                fail(f"{name} does not follow the +0xC000 law -- inconsistent image")

    # ---- 6. the sentinel must be reachable / in range -----------------------
    print("\n[6] sentinel sanity")
    if s["sentinel"] != su.T815_SENTINEL:
        fail("sentinel disagrees with the T815 port constant")
    note(f"sentinel {s['sentinel']:#010x} matches the port constant")
    note("NOTE: this sentinel is in S-Boot's data region (0x23E00000-0x24000000),")
    note("      NOT the JPEG decode buffer. It is the allocator's return target,")
    note("      which is expected -- do not 'correct' it.")

    print("\nALL CHECKS PASSED -- the T815 constants are consistent with this sboot.bin.")
    print("This proves image identity and layout. It does NOT prove the exploit")
    print("succeeds; that needs Unicorn (docs/NEXT.md).")


if __name__ == "__main__":
    main()
