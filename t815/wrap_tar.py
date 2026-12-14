#!/usr/bin/env python3
"""wrap_tar.py -- wrap a param.bin in the tar that Eros/Odin flashes.

Eros (and Odin) do not have a PARAM slot. They read the *partition name* from the
member name inside a tar: a member called `param.bin` goes to the PARAM partition.
So any raw PARAM image -- a probe, the stock restore, or a dump read off the tablet --
is flashed by wrapping it as one member called `param.bin`.

The tar is normalised (fixed mtime, uid 0, mode 0644) so the same input always gives
the same output and its hash is worth comparing.

Usage:
    python3 t815/wrap_tar.py param.bin --out dist
    python3 t815/wrap_tar.py /sdcard/PARAM-stock.bin --out . --name PARAM-stock

Outputs, in --out:
    <name>.tar      one member `param.bin`
    <name>.tar.md5  the same tar bytes followed by its md5, which is what Odin's
                    md5-suffixed packages are
"""
from __future__ import annotations

import argparse
import hashlib
import io
import sys
import tarfile
from pathlib import Path

MEMBER_NAME = "param.bin"
PARTITION_BYTES = 0x800000


def looks_like_param(blob: bytes) -> tuple[bool, str]:
    """Reject obvious mistakes before they become a tar that flashes the wrong thing."""
    if len(blob) < 512:
        return False, f"only {len(blob)} bytes -- too small to be a PARAM image"
    if blob[:5] == b"ustar":
        return False, "this is the index page of a tar, not the param.bin inside it"
    # a whole-partition dump still starts with a tar header at offset 0, so the
    # same test covers a raw param.bin and an 8 MiB dump read off the device
    if blob[257:262] != b"ustar":   # 5 bytes: ustar\0, not 6
        return False, ("does not start with a ustar header at offset 0 -- a PARAM image "
                       "is a tar (or a full-partition dump that starts with one); this "
                       "does not look like either")
    return True, "ok"


def build_tar(blob: bytes) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as t:
        info = tarfile.TarInfo(MEMBER_NAME)
        info.size = len(blob)
        info.mode = 0o644
        info.uid = 0
        info.gid = 0
        info.uname = ""
        info.gname = ""
        info.mtime = 0
        t.addfile(info, io.BytesIO(blob))
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", type=Path, help="the param.bin to wrap")
    ap.add_argument("--out", type=Path, default=Path("dist"))
    ap.add_argument("--name", default=None,
                    help="base name for the outputs (default: PARAM, or the input's stem)")
    args = ap.parse_args()

    blob = args.image.read_bytes()
    ok, why = looks_like_param(blob)
    if not ok:
        print(f"REFUSED: {args.image}: {why}", file=sys.stderr)
        return 2

    name = args.name or "PARAM"
    args.out.mkdir(parents=True, exist_ok=True)
    tar = build_tar(blob)
    md5 = hashlib.md5(tar).hexdigest()

    tar_path = args.out / f"{name}.tar"
    md5_path = args.out / f"{name}.tar.md5"
    tar_path.write_bytes(tar)
    md5_path.write_bytes(tar + md5.encode())   # Odin's md5-suffixed form

    print(f"input  {args.image}  {len(blob):,} bytes")
    print(f"       sha256 {hashlib.sha256(blob).hexdigest()}")
    print(f"wrote  {tar_path}  {len(tar):,} bytes  (member: {MEMBER_NAME})")
    print(f"wrote  {md5_path}  md5 of tar {md5}")
    print()
    print("Flash it in the AP slot of Eros. Not BL.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
