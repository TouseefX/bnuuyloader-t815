#!/usr/bin/env python3
"""compare_param.py -- compare a PARAM dumped from the device with the build input.

Comparing whole-file hashes is the wrong test. A device dump is the entire 8 MiB
partition, so its sha256 can never equal `param-stock.bin`, which is 1,157,120 bytes
and ends where the tar ends. The right test is member by member, and it needs one
exception: `logo.jpg` may legitimately differ, because a device re-saves its own boot
logo (measured on a T815: 96,953 bytes against the factory 92,426, differing only in
the "POWERED BY android" wordmark).

Usage:
    python3 t815/compare_param.py dump.bin param-stock.bin

Exit codes:
    0  every member except logo.jpg is identical -- this dump is compatible
    1  a member other than logo.jpg differs -- a different build, do not flash
    2  the files are not both PARAM-shaped tars -- wrong input
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

PARTITION_BYTES = 0x800000
# The one member a device is allowed to have re-saved for itself.
TOLERATED = {"logo.jpg"}


def walk(blob: bytes) -> list[tuple[str, int, int, bytes]]:
    """Return (name, size, header_offset, data) for each ustar member."""
    out = []
    off = 0
    while off + 512 <= len(blob):
        head = blob[off:off + 512]
        if head[:100].strip(b"\0") == b"":
            break
        name = head[:100].split(b"\0")[0].decode("latin-1")
        try:
            size = int(head[124:136].split(b"\0")[0].strip() or b"0", 8)
        except ValueError:
            break
        out.append((name, size, off, blob[off + 512:off + 512 + size]))
        off += 512 + ((size + 511) // 512) * 512
    return out


def header_ok(head: bytes) -> bool:
    """A ustar header's checksum is the sum of its bytes with the field read as spaces."""
    try:
        want = int(head[148:156].split(b"\0")[0].strip(), 8)
    except ValueError:
        return False
    got = sum(head[:148]) + 32 * 8 + sum(head[156:512])
    return want == got


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dump", type=Path, help="the image read back from the device")
    ap.add_argument("stock", type=Path, help="param-stock.bin, the build input")
    args = ap.parse_args()

    dump = args.dump.read_bytes()
    stock = args.stock.read_bytes()

    print(f"dump : {args.dump.name}  {len(dump):,} bytes  sha256 {hashlib.sha256(dump).hexdigest()}")
    print(f"stock: {args.stock.name}  {len(stock):,} bytes  sha256 {hashlib.sha256(stock).hexdigest()}")
    if len(dump) == PARTITION_BYTES:
        print(f"       the dump is the whole {PARTITION_BYTES // 1024 // 1024} MiB partition, "
              f"which is why the whole-file hashes cannot match")

    dm, sm = walk(dump), walk(stock)
    if not dm or not sm:
        print("\nREFUSED: one of these is not a PARAM tar image.")
        return 2

    bad_headers = [n for n, s, o, d in dm if not header_ok(dump[o:o + 512])]
    print(f"\ntar headers with a bad checksum: {len(bad_headers)}")
    print(f"members: dump {len(dm)}, stock {len(sm)}")

    stock_by_name = {n: (s, d) for n, s, o, d in sm}
    failures: list[str] = []
    tolerated: list[str] = []

    print(f"\n{'member':<40}{'dump':>10}{'stock':>10}  verdict")
    print("-" * 78)
    for name, size, _off, data in dm:
        if name not in stock_by_name:
            print(f"{name:<40}{size:>10}{'-':>10}  ONLY IN DUMP")
            failures.append(name)
            continue
        ssize, sdata = stock_by_name[name]
        same = hashlib.sha256(data).digest() == hashlib.sha256(sdata).digest()
        if same:
            verdict = "identical"
        elif name in TOLERATED:
            verdict = f"differs (allowed: device re-saves this, {size - ssize:+,} bytes)"
            tolerated.append(name)
        else:
            verdict = "*** DIFFERS ***"
            failures.append(name)
        print(f"{name:<40}{size:>10}{ssize:>10}  {verdict}")

    for name in stock_by_name:
        if name not in {n for n, *_ in dm}:
            print(f"{name:<40}{'-':>10}{stock_by_name[name][0]:>10}  MISSING FROM DUMP")
            failures.append(name)

    print()
    if tolerated:
        print(f"note: {', '.join(tolerated)} differs and that is expected -- see docs/FLASH.md")
    if failures:
        print("VERDICT: NOT COMPATIBLE")
        print("These members differ and are not allowed to:")
        for n in failures:
            print(f"  - {n}")
        print("\nThis dump is a different build than the one this port was measured against.")
        print("Do not flash an image built from the other stock. Re-derive the constants.")
        return 1

    print("VERDICT: COMPATIBLE")
    print("Every member except logo.jpg is byte-identical to the build input, so the")
    print("constants this port derived (runtime base, allocator sentinel, geometry) apply.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
