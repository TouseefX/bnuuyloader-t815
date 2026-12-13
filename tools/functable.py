#!/usr/bin/env python3
"""functable.py -- derive the T815 S-Boot function table with explicit evidence.

METHOD. The sibling ports publish an address list for the SM-T810. Those
addresses do not transfer (FINDINGS.md §2). But they are excellent
*hypotheses*. So each one is treated as "the function is somewhere near here",
and then scored on evidence read out of the T815 instruction stream:

  callers   -- how many distinct functions `bl` into it. A libc-style helper
               called from all over the image is `malloc`; a leaf with one
               caller is not. This is the strongest signal available.
  spread    -- how far apart those callers are. A routine used by both the
               eMMC layer and the UI layer has widely spaced callers.
  position  -- distance from the T810 hypothesis address. Weak, used only to
               break ties, never as the primary reason.

Nothing is assigned on position alone. A function with no structural support
is reported UNRESOLVED rather than guessed -- a wrong call target in this
exploit is a hang, and a hang before the hand-back is the brick case.

Usage:
    python3 tools/functable.py path/to/sboot.bin [--json out.json]
"""
from __future__ import annotations

import argparse
import bisect
import json
import struct

from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs

RUNTIME_BASE = 0x23DE2000

# Hypotheses from BruninTech/bnuuyloader-t810 (T810XXS2DTK2). NOT addresses to
# use -- starting points for the search, nothing more.
T810_HYPOTHESES = {
    "printf": 0x23E05928,
    "boot": 0x23E06B14,
    "malloc": 0x23E071F8,
    "malloc_large": 0x23E07350,
    "free": 0x23E07374,
    "load_logo": 0x23E07CEC,
    "find_part_by_name": 0x23E083C8,
    "load_file": 0x23E0A664,
    "jpeg_wrapper": 0x23E1485C,
    "decode_and_draw": 0x23E14AA0,
    "put_pixel": 0x23E13F78,
}

# How far either side of a hypothesis its replacement may plausibly sit. The
# largest observed T815 shift is 0x1CC; this leaves headroom without letting a
# candidate wander into an unrelated part of the image.
SEARCH_RADIUS = 0x400


def function_starts(data: bytes) -> list[int]:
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


def call_graph(data: bytes) -> dict[int, set[int]]:
    """file_offset_of_caller -> set of called runtime addresses.

    BL is `0xEB` in the top byte (cond=AL). The target is
    pc + 8 + sign_extend(imm24) * 4.
    """
    n = len(data)
    graph: dict[int, set[int]] = {}
    for off in range(0, n - 4, 4):
        w = struct.unpack_from("<I", data, off)[0]
        if (w >> 24) != 0xEB:
            continue
        imm = w & 0xFFFFFF
        if imm & 0x800000:
            imm -= 0x1000000
        target = RUNTIME_BASE + off + 8 + imm * 4
        graph.setdefault(off, set()).add(target)
    return graph


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sboot")
    ap.add_argument("--json", type=str, default=None)
    args = ap.parse_args()

    data = open(args.sboot, "rb").read()
    starts = function_starts(data)
    graph = call_graph(data)

    # invert: runtime target -> list of caller function starts (runtime)
    callers: dict[int, set[int]] = {}
    for off, targets in graph.items():
        k = bisect.bisect_right(starts, off)
        if not k:
            continue
        fn = RUNTIME_BASE + starts[k - 1]
        for t in targets:
            callers.setdefault(t, set()).add(fn)

    print(f"sboot.bin {len(data)} bytes, {len(starts)} function entries")
    print(f"{len(graph)} call instructions, {len(callers)} distinct targets\n")
    print(f"{'name':18} {'candidate':>11} {'d':>7} {'callers':>8} {'spread':>8}  basis")
    print("-" * 84)

    table: dict[str, dict] = {}
    for name, hyp in T810_HYPOTHESES.items():
        lo, hi = hyp - SEARCH_RADIUS, hyp + SEARCH_RADIUS
        cands = [s for s in starts if lo <= RUNTIME_BASE + s <= hi]
        if not cands:
            print(f"{name:18} {'-':>11} {'-':>7} {'-':>8} {'-':>8}  UNRESOLVED (no function near hypothesis)")
            table[name] = dict(status="unresolved", reason="no function near hypothesis")
            continue

        scored = []
        for s in cands:
            rt = RUNTIME_BASE + s
            cs = callers.get(rt, set())
            n = len(cs)
            spread = (max(cs) - min(cs)) if len(cs) > 1 else 0
            scored.append((n, spread, -(abs(rt - hyp)), rt, cs))

        # rank by caller count, then spread, then proximity
        scored.sort(reverse=True)
        best = scored[0]
        n, spread, negdist, rt, cs = best

        if n == 0:
            basis = "UNRESOLVED (no callers; position alone is not evidence)"
            table[name] = dict(status="unresolved", reason="no callers")
        elif n == 1:
            basis = "WEAK (single caller)"
            table[name] = dict(status="weak", address=rt, callers=n, spread=spread)
        else:
            basis = f"OK ({n} callers, spread {spread:#x})"
            table[name] = dict(status="ok", address=rt, callers=n, spread=spread)

        d = rt - hyp
        print(f"{name:18} {rt:#011x} {d:+#7x} {n:8d} {spread:#8x}  {basis}")

    print()
    ok = [k for k, v in table.items() if v["status"] == "ok"]
    weak = [k for k, v in table.items() if v["status"] == "weak"]
    bad = [k for k, v in table.items() if v["status"] == "unresolved"]
    print(f"summary: {len(ok)} resolved on structural evidence, "
          f"{len(weak)} weak, {len(bad)} unresolved")
    if bad:
        print(f"  unresolved: {', '.join(bad)}")
    print()
    print("A 'resolved' entry means: a function exists there AND multiple distant")
    print("callers invoke it, consistent with that routine's role. It is evidence,")
    print("not proof of identity -- Unicorn validation is still required before use.")

    if args.json:
        with open(args.json, "w") as fh:
            json.dump(table, fh, indent=2)
        print(f"\nwrote {args.json}")


if __name__ == "__main__":
    main()
