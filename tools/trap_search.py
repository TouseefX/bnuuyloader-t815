#!/usr/bin/env python3
"""Offline research search for the T815 JPEG trap block, using S-Boot as oracle.

This deliberately has NO Pillow-decoder shortcut: each candidate is JPEG-encoded
at the full 2048x2049 geometry, then run through the real S-Boot image_decode and
allocator in tools/full_decode.py. Pillow's pixel output is not an oracle for S-Boot.

The allocator's size/free checks are S-Boot behavior, not a limit in this script:
    1 <= size <= 0x1ffff0, free != 0, next in the mapped DRAM window.
A valid result from this research tool is NOT a safe-to-flash PARAM. It only means
those three header predicates matched in the emulator. Never feed this output to a
flashing tool; full on-device safety and hand-back remain unverified.

Example (slow; real decoder is about 5 seconds per candidate):
    python3 tools/trap_search.py --sboot stock/sboot.bin --max-evals 50 \
        --out /tmp/trap-search

An optional starting block is a NumPy 8x8x3 RGB .npy file. Without one, the tool
starts from the zero block and mutates individual pixels/channels. It writes only
research JPEG/NPY/JSON files, never a PARAM or tar package.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from full_decode import LARGE_BASE, decode as decode_image  # noqa: E402

W, H = 2048, 2049
BLOCK_X, BLOCK_Y, BLOCK_SIZE = 0, 2041, 8
SIZE_MIN, SIZE_MAX = 1, 0x1FFFF0
NEXT_MIN, NEXT_MAX = 0x23E00000, 0x25100000


def jpeg_for(block, art: Path | None = None) -> bytes:
    """Encode a candidate on the complete, aligned T815 canvas."""
    import numpy as np
    from PIL import Image

    canvas = Image.new("RGB", (W, H), (0, 0, 0))
    if art is not None:
        image = Image.open(art).convert("RGB")
        canvas.paste(image.resize((1536, H - BLOCK_SIZE)), ((W - 1536) // 2, 0))
    pixels = np.asarray(block, dtype=np.int16)
    if pixels.shape != (8, 8, 3):
        raise ValueError(f"block must have shape (8, 8, 3), got {pixels.shape}")
    if pixels.min() < 0 or pixels.max() > 255:
        raise ValueError("RGB channels must be in 0..255")
    px = canvas.load()
    for y in range(8):
        for x in range(8):
            px[BLOCK_X + x, BLOCK_Y + y] = tuple(int(v) for v in pixels[y, x])
    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=100, subsampling=0)
    return buf.getvalue()


def header_from_sboot(sboot: bytes, jpeg: bytes) -> tuple[bytes, dict]:
    """Return real S-Boot heap head bytes and basic decode status."""
    uc, status, _r0, faults, _stats = decode_image(sboot, jpeg, sp_malloc=1, watch=False)
    head = bytes(uc.mem_read(LARGE_BASE, 16))
    return head, {"status": status, "faults": len(faults)}


def fields(head: bytes) -> dict:
    return {
        "size": int.from_bytes(head[0:4], "little"),
        "free": head[4],
        "next": int.from_bytes(head[8:12], "little"),
        "prev": int.from_bytes(head[12:16], "little"),
    }


def score(head: bytes) -> float:
    """Continuous distance to allocator-valid header predicates; lower is better."""
    f = fields(head)
    value = 0.0
    size = f["size"]
    if size < SIZE_MIN:
        value += 100.0 + (SIZE_MIN - size) / SIZE_MAX
    elif size > SIZE_MAX:
        value += 100.0 + (size - SIZE_MAX) / SIZE_MAX
    if f["free"] == 0:
        value += 25.0
    nxt = f["next"]
    if nxt < NEXT_MIN:
        value += (NEXT_MIN - nxt) / 65536.0
    elif nxt >= NEXT_MAX:
        value += (nxt - NEXT_MAX) / 65536.0
    return value


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sboot", type=Path, required=True, help="matching T815 sboot.bin")
    ap.add_argument("--art", type=Path, help="optional visible art above the trap block")
    ap.add_argument("--seed-npy", type=Path, help="starting RGB block, shape 8x8x3")
    ap.add_argument("--max-evals", type=int, default=20, help="maximum real-decoder runs (about 5 s each)")
    ap.add_argument("--seed", type=int, default=815, help="PRNG seed for repeatability")
    ap.add_argument("--out", type=Path, default=Path("/tmp/trap-search"), help="output basename")
    ap.add_argument("--cache", type=Path, help="optional JSON response cache")
    args = ap.parse_args()
    if args.max_evals < 1:
        ap.error("--max-evals must be positive")

    import numpy as np
    args.out.parent.mkdir(parents=True, exist_ok=True)
    sboot = args.sboot.read_bytes()
    block = (np.load(args.seed_npy).astype(np.int16) if args.seed_npy
             else np.zeros((8, 8, 3), dtype=np.int16))
    if block.shape != (8, 8, 3) or block.min() < 0 or block.max() > 255:
        ap.error("seed block must be 8x8x3 RGB values in 0..255")
    rng = random.Random(args.seed)
    cache = json.loads(args.cache.read_text()) if args.cache and args.cache.exists() else {}
    if args.cache:
        args.cache.parent.mkdir(parents=True, exist_ok=True)
    sboot_hash = hashlib.sha256(sboot).hexdigest()

    def evaluate(candidate):
        jpeg = jpeg_for(candidate, args.art)
        key = sboot_hash + ":" + hashlib.sha256(jpeg).hexdigest()
        if key in cache:
            h = bytes.fromhex(cache[key]["head"])
            meta = cache[key]["decode"]
        else:
            h, meta = header_from_sboot(sboot, jpeg)
            cache[key] = {"head": h.hex(), "decode": meta}
            if args.cache:
                args.cache.write_text(json.dumps(cache, indent=2))
        return jpeg, h, meta, score(h)

    current = block.copy()
    t0 = time.monotonic()
    # Greedy, reproducible whole-block mutations. Every candidate is evaluated by
    # S-Boot. The step size shrinks after a full pass with no improvement.
    steps = [48, 24, 12, 6, 3, 1]
    evals = 1
    step_index = 0
    jpeg, h, meta, sc = evaluate(current)
    best = (sc, h, current.copy(), jpeg, meta)
    print(f"eval 1: score={sc:9.3f} head={h.hex()} status={meta['status']} "
          f"faults={meta['faults']}", flush=True)
    while evals < args.max_evals and best[0] != 0:
        step = steps[step_index]
        proposal = best[2].copy()
        y, x, ch = rng.randrange(8), rng.randrange(8), rng.randrange(3)
        delta = rng.choice((-step, step))
        proposal[y, x, ch] = max(0, min(255, int(proposal[y, x, ch]) + delta))
        if np.array_equal(proposal, best[2]):
            continue
        jpeg, h, meta, sc = evaluate(proposal)
        evals += 1
        if sc < best[0]:
            best = (sc, h, proposal.copy(), jpeg, meta)
            step_index = max(0, step_index - 1)
        elif evals % max(1, 8) == 0:
            step_index = min(len(steps) - 1, step_index + 1)
        f = fields(h)
        print(f"eval {evals:>4}: score={sc:9.3f} size={f['size']:#010x} "
              f"free={f['free']:#04x} next={f['next']:#010x} "
              f"status={meta['status']} faults={meta['faults']}", flush=True)
        if sc == 0:
            best = (sc, h, proposal.copy(), jpeg, meta)
            break

    sc, h, block, jpeg, meta = best
    stem = args.out
    Path(str(stem) + ".jpg").write_bytes(jpeg)
    np.save(str(stem) + ".npy", block.astype(np.uint8))
    report = {
        "warning": "offline emulator result only; NOT safe-to-flash evidence",
        "geometry": [W, H], "block_origin": [BLOCK_X, BLOCK_Y],
        "evaluations": evals, "elapsed_seconds": round(time.monotonic() - t0, 2),
        "score": sc, "header_hex": h.hex(), "fields": fields(h),
        "decode": meta, "jpeg_sha256": hashlib.sha256(jpeg).hexdigest(),
    }
    Path(str(stem) + ".json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if sc == 0:
        print("PREDICATE MATCH ONLY. This is not a boot-safety or flash authorization.")
        return 0
    print("No allocator-valid header found within this evaluation budget.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
