#!/usr/bin/env python3
"""rescue.py -- identify a PARAM dump and compute the extent hash.

The rescue identifies "the loader's part of PARAM" by the SHA-256 of its first
*extent* bytes. Upstream's extent (0x700000) is for an 8 MiB T810 PARAM. The T815
firmware image is 1,157,120 bytes, so that extent is not computable from it at all.

This tool does not decide the extent. It reports what each candidate would be, so
that a full dump can be told from a firmware image and the real boundary can be
found by diffing two dumps taken across a reboot.

Usage:
    python3 t815/rescue.py --identify --param PARAM.bin
    python3 t815/rescue.py --param PARAM.bin --extent 0x118200
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

# The PARAM partition itself (from the PIT): 16384 sectors of 512 = 8 MiB.
PARTITION_BYTES = 0x800000
# Upstream's T810 constant. Kept as a named value so it is never confused with a
# T815 number.
UPSTREAM_EXTENT = 0x700000
# What the T815 firmware image contains.
T815_IMAGE_BYTES = 1157120


def tar_end(data: bytes) -> int | None:
    """Where the ustar archive ends, or None if it does not parse."""
    off = 0
    last = 0
    while off + 512 <= len(data):
        hdr = data[off:off + 512]
        if hdr == b"\0" * 512:
            break
        if hdr[257:262] != b"ustar":
            return None
        try:
            size = int(hdr[124:136].split(b"\0")[0].strip() or b"0", 8)
        except ValueError:
            return None
        off += 512 + ((size + 511) // 512) * 512
        last = off
    return last or None


def candidates(data: bytes) -> list[tuple[int, str, bool]]:
    end = tar_end(data)
    out = [
        (UPSTREAM_EXTENT, "upstream T810 extent", UPSTREAM_EXTENT <= len(data)),
        (T815_IMAGE_BYTES, "T815 firmware image size", T815_IMAGE_BYTES <= len(data)),
        (len(data), "this dump, whole", True),
        (PARTITION_BYTES, "the whole PARAM partition", PARTITION_BYTES <= len(data)),
    ]
    if end:
        out.insert(0, (end, "tar end (members only)", True))
        out.insert(1, (end + 0x2600, "tar end + 0x2600 (trailing region)", True))
    seen = set()
    uniq = []
    for v, label, fits in out:
        if v in seen:
            continue
        seen.add(v)
        uniq.append((v, label, fits))
    return uniq


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--param", required=True, type=Path)
    ap.add_argument("--extent", type=lambda t: int(t, 0), default=None,
                    help="compute the identification hash for this many bytes")
    ap.add_argument("--identify", action="store_true",
                    help="report every candidate extent for this dump")
    args = ap.parse_args()

    data = args.param.read_bytes()
    print(f"{args.param}: {len(data)} bytes")
    full = len(data) >= PARTITION_BYTES
    print(f"  is it a whole partition? {'yes' if full else 'NO -- it is a firmware image'}")

    end = tar_end(data)
    if end is None:
        print("  the tar does not parse as ustar")
    else:
        print(f"  tar ends at {end:#x}; {len(data) - end} bytes follow it")

    if args.extent is not None:
        if args.extent > len(data):
            print(f"\nREFUSED: extent {args.extent:#x} is past the end of this dump "
                  f"({len(data):#x}).\n"
                  f"  A rescue built on it would hash bytes this file does not have.",
                  file=sys.stderr)
            raise SystemExit(2)
        h = hashlib.sha256(data[:args.extent]).hexdigest()
        print(f"\nextent {args.extent:#x} ({args.extent} bytes)")
        print(f"  sha256 {h}")
        if args.extent == UPSTREAM_EXTENT:
            print("  NOTE: this is upstream's T810 constant. Confirm it is right for "
                  "T815 before using it.")
        return

    if not args.identify:
        ap.error("give --identify or --extent")

    print("\ncandidate extents:")
    print(f"  {'extent':>12}  {'bytes':>10}  {'sha256':64}  what")
    for value, label, fits in candidates(data):
        if fits:
            h = hashlib.sha256(data[:value]).hexdigest()
        else:
            h = "-- not computable from this dump --"
        print(f"  {value:#12x}  {value:10}  {h}  {label}")

    print()
    if not full:
        print("This is a firmware image, not a partition dump. The bytes between its")
        print("end and the partition end are on the tablet and not here, so no extent")
        print("larger than the file can be checked. Take a full dump before choosing.")
    else:
        print("This is a whole partition. To find where S-Boot stops rewriting,")
        print("dump it twice across one reboot and diff; the extent must cover every")
        print("byte that differs, and nothing after it.")


if __name__ == "__main__":
    main()
