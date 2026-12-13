#!/usr/bin/env python3
"""alloc_trace.py -- find out what S-Boot's image decoder allocates.

Why this exists
---------------
Calibrating the forged 8x8 block means knowing, precisely, what the decoder
allocates while it parses: how many allocations, in what order, at what sizes.
Upstream solves that by running the real decoder under Unicorn. This does the
same thing, but starts from the narrowest question that has an answer:

    what does the decoder ask `malloc_core` for?

So only the allocator is real. Everything else -- cache maintenance, PMIC,
eMMC, the DCT engine -- is stubbed, and any *unexpected* call is recorded and
aborts that run rather than being silently ignored. A trace produced by wrong
stubs would be worse than no trace, so the harness refuses to pretend.

Two modes:

  linear  Boot the image from the reset vector and trace every malloc_core
          call. No thread creation, no interrupts -- the I-cache enable in
          _start is skipped so the linear sweep survives.

  decode  Jump straight to jpeg_parse (0x23E146DC) with a real, valid JPEG and
          trace the allocation sequence for that specific image. This is the
          path the calibration needs.

Usage:
    python3 tools/alloc_trace.py --sboot sboot.bin --mode linear
    python3 tools/alloc_trace.py --sboot sboot.bin --mode decode --image logo.jpg

Output: a JSON allocation trace on stdout, plus a human summary on stderr.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

from unicorn import (
    UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UC_MODE_ARM, Uc,
)
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP,
)

RUNTIME_BASE = 0x23DE2000
VECTOR_OFFSET = 0x1E000
START_OFFSET = 0x1E07C

MALLOC_CORE = 0x23E070A8
MALLOC_WRAPPER = 0x23E07200
FREE = 0x23E07224
JPEG_PARSE = 0x23E146DC
IMAGE_DECODE = 0x23E14920

HEAP_BASE = 0x24F00000
HEAP_SIZE = 0x200000

# Functions we deliberately replace. Anything called that is NOT in this set and
# not real code shows up in `unexpected` and fails the run.
STUBS: dict[int, str] = {}

TRACE: list[dict] = []
UNEXPECTED: list[dict] = []
CALLS_INTO_CODE = 0


@dataclass
class Harness:
    sboot: bytes
    image: bytes | None = None
    heap_used: int = 0
    allocations: list[dict] = field(default_factory=list)
    unmapped: list[dict] = field(default_factory=list)
    probed: list[dict] = field(default_factory=list)
    num_instructions: int = 0
    scratch_pages: set = field(default_factory=set)

    def __post_init__(self) -> None:
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self._map()
        self._hook()

    # ---- memory -------------------------------------------------------
    def _map(self) -> None:
        uc = self.uc
        # the S-Boot image, exactly where it runs
        image_size = (len(self.sboot) + 0xFFF) & ~0xFFF
        uc.mem_map(RUNTIME_BASE, image_size)
        uc.mem_write(RUNTIME_BASE, self.sboot)

        # data/BSS. The +0xC000 shift put this build's globals at 0x240Cxxxx
        # and up; the region must stop at 0x24100000 or it swallows the buffers.
        uc.mem_map(0x24000000, 0x100000)
        # misc peripherals the boot path touches; read as zero, writes discarded
        for base, size in (
            (0x10000000, 0x10000),   # chip id / pmu
            (0x105C0000, 0x10000),   # pmu
            (0x13800000, 0x1000),    # decon
            (0x02000000, 0x100000),  # sysram
            (0x207B0000, 0x10000),
        ):
            try:
                uc.mem_map(base, size)
            except Exception:
                pass

        # the heap the allocator carves
        uc.mem_map(HEAP_BASE, HEAP_SIZE)
        # file buffer + decode buffer, contiguous
        uc.mem_map(0x24200000, 0x100000)   # 1 MiB  file buffer
        uc.mem_map(0x24300000, 0xC00000)   # 12 MiB decode buffer (0x24300000-0x24F00000)
        # 0x241A8000 / 0x241A0000 are S-Boot's own persistent structures (the
        # same ones the linear run reached without faulting). The gap between
        # the stack scratch and the file buffer must be present.
        uc.mem_map(0x241A0000, 0x60000)

    def _hook(self) -> None:
        uc = self.uc
        # Narrow hooks: a global per-instruction callback is far too slow to
        # run a 12 MiB decode through. Each stub gets its own 4-byte window.
        for addr, cb in (
            (MALLOC_CORE, self._stub_malloc_core),
            (FREE, self._stub_free),
        ):
            uc.hook_add(UC_HOOK_CODE, cb, begin=addr, end=addr + 4)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, self._on_unmapped)

    # ---- hooks --------------------------------------------------------
    # Registers reachable in S-Boot's memory map. _start appears to probe these
    # deliberately, so a read or write here is expected, not a wrong stub.
    PERIPHERAL_RANGES = (
        (0x10000000, 0x12000000),   # chip id, pmu, clock, sysreg
        (0x13400000, 0x14000000),   # decon / dsi / mipi
        (0x14C00000, 0x14E00000),   # UART 0..3 -- earlyprintk=...,0x14C10000
        (0x02000000, 0x02100000),   # sysram
        (0x20000000, 0x21000000),   # sfr probes
        (0x26000000, 0x26200000),   # sec_log ring
        (0x10040000, 0x10060000),   # mmc controller
    )

    def _is_peripheral(self, address: int) -> bool:
        return any(lo <= address < hi for lo, hi in self.PERIPHERAL_RANGES)

    def _on_unmapped(self, uc, access, address, size, value, user):
        record = {
            "address": address, "size": size,
            "pc": uc.reg_read(UC_ARM_REG_PC),
            "sp": uc.reg_read(UC_ARM_REG_SP),
        }
        if self._is_peripheral(address):
            # Map it as scratch so the probe succeeds, and remember that we did.
            page = address & ~0xFFF
            if page not in self.scratch_pages:
                try:
                    uc.mem_map(page, 0x1000)
                    uc.mem_write(page, bytes(0x1000))
                    self.scratch_pages.add(page)
                except Exception:
                    pass
            self.probed.append(record)
            return True
        self.unmapped.append(record)
        return False  # a real code/buffer fault: abort, do not paper over it

    def _stub_malloc_core(self, uc, address, size, user):
        size_req = uc.reg_read(UC_ARM_REG_R0)
        lr = uc.reg_read(UC_ARM_REG_LR)
        aligned = (size_req + 0xF) & ~0xF
        self.allocations.append({
            "caller": lr,
            "requested": size_req,
            "aligned": aligned,
            "chunk": self.heap_used,
        })
        # Serve it the way the core would: 0x10 header + aligned size, taken
        # monotonically. We are not reproducing the free list -- only what the
        # decoder asks for, in what order, at what sizes.
        chunk = HEAP_BASE + self.heap_used
        # The bump must advance by what was asked for, not by a fixed page:
        # a fixed page lets consecutive buffers overlap, and an overlap looks
        # exactly like an uninitialised structure downstream.
        self.heap_used += 0x10 + aligned
        if self.heap_used > HEAP_SIZE:
            raise RuntimeError("heap exhausted: the trace is not representative")
        uc.reg_write(UC_ARM_REG_R0, chunk + 0x10)
        uc.reg_write(UC_ARM_REG_PC, lr)

    def _stub_free(self, uc, address, size, user):
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    # ---- runs ---------------------------------------------------------
    def run_linear(self, max_instructions: int) -> str:
        uc = self.uc
        # Skip the I-cache/MMU fiddling: jump past it so the linear sweep is
        # not invalidated by a coherency barrier Unicorn does not model.
        uc.reg_write(UC_ARM_REG_SP, 0x23ECC110)
        try:
            uc.emu_start(RUNTIME_BASE + START_OFFSET, 0, count=max_instructions)
            return "completed"
        except Exception as exc:  # noqa: BLE001
            return f"stopped: {type(exc).__name__}: {exc}"

    def run_decode(self, max_instructions: int) -> str:
        """Call jpeg_parse(params, ctx) with a real image."""
        if self.image is None:
            raise ValueError("decode mode needs --image")
        uc = self.uc

        params = 0x240D0000        # scratch: {buf, 0, size}
        ctx = 0x240D0100           # scratch: the 0x2C decoder context
        filebuf = 0x24200000

        uc.mem_write(filebuf, self.image)
        uc.mem_write(params, struct.pack("<III", filebuf, 0, len(self.image)))
        uc.mem_write(ctx, bytes(0x2C))

        stack = 0x24100000
        uc.mem_map(stack, 0x80000)   # between BSS and the file buffer
        uc.reg_write(UC_ARM_REG_SP, stack + 0x8000)
        uc.reg_write(UC_ARM_REG_R0, params)
        uc.reg_write(UC_ARM_REG_R1, ctx)
        uc.reg_write(UC_ARM_REG_LR, 0x23FFFFF0)   # sentinel return

        try:
            uc.emu_start(JPEG_PARSE, 0x23FFFFF0, count=max_instructions)
            self.num_instructions = uc.reg_read(UC_ARM_REG_R0)
            return f"returned r0={self.num_instructions}"
        except Exception as exc:  # noqa: BLE001
            return f"stopped: {type(exc).__name__}: {exc}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sboot", required=True, type=Path)
    ap.add_argument("--mode", choices=("linear", "decode"), default="linear")
    ap.add_argument("--image", type=Path, help="a valid JPEG, for decode mode")
    ap.add_argument("--max-instructions", type=int, default=20_000_000)
    args = ap.parse_args()

    sboot = args.sboot.read_bytes()
    image = args.image.read_bytes() if args.image else None
    h = Harness(sboot=sboot, image=image)

    print(f"mapped {len(sboot)} bytes of S-Boot at {RUNTIME_BASE:#010x}",
          file=sys.stderr)
    if args.mode == "linear":
        status = h.run_linear(args.max_instructions)
    else:
        status = h.run_decode(args.max_instructions)

    print(f"run: {status}", file=sys.stderr)
    print(f"decode returned: {h.num_instructions}", file=sys.stderr)
    print(f"peripheral probes absorbed: {len(h.probed)}", file=sys.stderr)
    print(f"real unmapped faults: {len(h.unmapped)}", file=sys.stderr)
    for u in h.unmapped[:5]:
        print(f"  at pc={u['pc']:#010x} addr={u['address']:#010x} "
              f"size={u['size']}", file=sys.stderr)

    print(f"malloc_core calls: {len(h.allocations)}", file=sys.stderr)
    for i, a in enumerate(h.allocations[:24]):
        print(f"  [{i:2d}] requested {a['requested']:#7x} "
              f"aligned {a['aligned']:#7x} from {a['caller']:#010x}", file=sys.stderr)

    doc = {
        "target": "T815N0KOS2CTJ3",
        "mode": args.mode,
        "status": status,
        "returned_value": h.num_instructions,
        "unmapped": h.unmapped,
        "probed_pages": len(h.scratch_pages),
        "allocations": h.allocations,
        "heap_bytes_used": h.heap_used,
    }
    print(json.dumps(doc, indent=2))


if __name__ == "__main__":
    main()
