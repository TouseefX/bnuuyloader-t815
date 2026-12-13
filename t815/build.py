#!/usr/bin/env python3
"""build.py -- assemble the exploit PARAM for the SM-T815.

THIS SCRIPT REFUSES TO PRODUCE A PARAM UNTIL EVERY PREREQUISITE IS REAL.
That is the point of it. A param.bin built with a guessed address or an
uncalibrated JPEG block does not fail loudly on the device -- it hangs before the
hand-back, which is the unrecoverable case.

Run it to see the current prerequisite state:

    python3 t815/build.py --sboot /path/to/sboot.bin --stock-param /path/to/param.bin

Prerequisites, in the order they must be satisfied:

  1. sboot.bin matches T815N0KOS2CTJ3     (automatic -- verified by hash/scan)
  2. param.bin is the stock one           (automatic -- logo.jpg present)
  3. the payload base address is known    (OPEN -- see docs/NEXT.md)
  4. the function table is complete       (OPEN -- 3 routines missing)
  5. the JPEG block is calibrated         (OPEN -- must be solved per bootloader)
  6. the payload is compiled              (blocked by 3 and 4)

Steps 1 and 2 are checked here. Steps 3-5 have no implementation yet and this
script will not pretend otherwise.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sboot_util as su  # noqa: E402

EXPECTED_SBOOT_SHA256 = "97cd00e2a4e01e06263f8e40baae8de80133e37628620c39508bb78308d36162"
EXPECTED_PARAM_SHA256 = "08ea259846dc2c97de0d1a684e11c738f5944fa96570b39f13a8098463a53d28"
EXPECTED_LOGO_SIZE = (1536, 2048)

# Prerequisites that have no implementation. Each is a real blocker, not a TODO.
UNRESOLVED = [
    ("payload base address",
     "The address image_decode (0x23E14920) is told to write into is not "
     "established. The PARAM reader context is known (0x240D14B0) but the "
     "output pointer is reached through a table, not an ldr-pc."),
    ("JPEG calibration",
     "The 8x8 block must be solved against jpeg_parse (0x23E146DC) and the "
     "blit dispatch in image_decode (0x23E14920), which is now identified "
     "-- but the base address above must come first."),
    ("payload compilation",
     "Cannot start until both above are resolved. The payload calls printf, "
     "malloc_core and free, all of which are now proven addresses."),
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_sboot(path: Path) -> bool:
    print(f"[1] sboot.bin  {path}")
    digest = sha256(path)
    print(f"    sha256 {digest}")
    if digest != EXPECTED_SBOOT_SHA256:
        print(f"    FAIL: expected {EXPECTED_SBOOT_SHA256}")
        print("    This port was written for that exact image. A different dump")
        print("    needs its own derivation -- do not proceed.")
        return False
    data = path.read_bytes()
    try:
        sentinel = su.find_large_heap_sentinel(data)
    except ValueError as exc:
        print(f"    FAIL: {exc}")
        return False
    print(f"    allocator sentinel {sentinel:#010x}  OK")
    return True


def check_param(path: Path) -> bool:
    import io
    import tarfile

    print(f"[2] param.bin  {path}")
    digest = sha256(path)
    print(f"    sha256 {digest}")
    if digest != EXPECTED_PARAM_SHA256:
        print(f"    FAIL: expected {EXPECTED_PARAM_SHA256}")
        return False
    try:
        with tarfile.open(fileobj=io.BytesIO(path.read_bytes())) as tf:
            names = [m.name for m in tf.getmembers()]
            if names.count("logo.jpg") != 1:
                print(f"    FAIL: expected exactly one logo.jpg, found {names.count('logo.jpg')}")
                return False
            member = next(m for m in tf.getmembers() if m.name == "logo.jpg")
            print(f"    {len(names)} members, logo.jpg at 0x{member.offset_data:x}")
    except tarfile.TarError as exc:
        print(f"    FAIL: not a tar archive: {exc}")
        return False
    print("    OK")
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sboot", type=Path, required=True)
    ap.add_argument("--stock-param", type=Path, required=True)
    ap.add_argument("--allow-incomplete", action="store_true",
                    help="report prerequisites without the final refusal "
                         "(does not bypass any check)")
    args = ap.parse_args()

    print("=" * 66)
    print("T815 exploit build -- prerequisite check")
    print("=" * 66)
    print()

    ok = True
    ok &= check_sboot(args.sboot)
    print()
    ok &= check_param(args.stock_param)
    print()

    print("[3..5] prerequisites with no implementation yet")
    for name, why in UNRESOLVED:
        print(f"    BLOCKED  {name}")
        for line in why.split(". "):
            if line:
                print(f"             {line.strip().rstrip('.')}.")

    print()
    print("=" * 66)
    if not ok:
        print("RESULT: input files do not match this port. Nothing produced.")
        raise SystemExit(1)

    print("RESULT: inputs verified, but 3 prerequisites are unimplemented.")
    print()
    print("No param.bin has been produced. This is deliberate: the failure mode")
    print("of a wrong build here is a hang before the hand-back, which on this")
    print("device is unrecoverable -- no console, no download mode, no PC.")
    print()
    print("See docs/NEXT.md for what closing each prerequisite requires.")
    raise SystemExit(2)


if __name__ == "__main__":
    main()
