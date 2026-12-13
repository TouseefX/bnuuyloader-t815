#!/usr/bin/env python3
"""heap_model.py -- S-Boot's allocator, reimplemented from malloc_core / free.

Read out of the disassembly, not guessed. The point is to replace the monotonic
bump the emulator used, so that an overflow past the decode buffer lands on a real
block header instead of on nothing -- which is the difference between "the emulator
aborted" and "the loader did something".

## The arena (after first malloc, from malloc_core 0x23E070A8)

    head 0x23ECD048 : size 0, free 0, next -> 0x24F00000, prev -> 0x24F00000
    blk  0x24F00000 : size 0x1FFFF0, free 1, next -> head, prev -> head

`r4 = 0x1FFFF0` is built as `movw #0xfff0 / movt #0x1f`, so the initial block is
2 MiB - 0x10.

## Block header, 0x10 bytes, payload at +0x10

    +0x00  size      words, the payload region
    +0x04  free      byte, 1 = on the free list
    +0x08  next      block
    +0x0c  prev      block

## malloc (0x23E070A8)

    ip = (request + 0xf) & ~0xf
    for each block on the list:
        if block.free and ip <= block.size:
            first fit wins; afterwards only a strictly smaller size displaces it
    if the remainder after splitting is <= 0x1f, do not split: hand back the whole
    block and mark it used. Otherwise split, and the *tail* becomes the returned
    block with size `ip`, while the surviving free block keeps the rest.

## free (0x23E07224)

    reads block.next from [ptr-8] and sets block.free at [ptr-0xc]
    then coalesces forward/backward by rewriting sizes and links

## Why this matters for the port

The decoder writes rows at `base + stride*r` with no bound. One row past the
buffer's last lands on the block header at 0x24F00000 -- size, free flag, next and
prev all attacker-controlled from that point on. `free` then dereferences
`[ptr-8]` as a block and writes through it. That is the primitive; this module
exists so it can be exercised instead of assumed.
"""
from __future__ import annotations

import struct

HEAD = 0x10
MIN_SPLIT = 0x20          # 0x23E0719C: cmp r2,#0x1f ; bhi -> split
HEAD_SENTINEL = 0x23ECD048
ARENA_BASE = 0x24F00000
ARENA_SIZE = 0x1FFFF0     # movw #0xfff0 / movt #0x1f


class Block:
    __slots__ = ("addr", "size", "free", "next", "prev")

    def __init__(self, addr, size, free, next_, prev):
        self.addr = addr
        self.size = size
        self.free = free
        self.next = next_
        self.prev = prev

    def __repr__(self) -> str:
        return (f"Block({self.addr:#010x} size={self.size:#x} "
                f"free={self.free} next={self.next:#010x} prev={self.prev:#010x})")

    def write_to(self, mem) -> None:
        mem.write_u32(self.addr, self.size)
        mem.write_u8(self.addr + 4, self.free)
        mem.write_u32(self.addr + 8, self.next)
        mem.write_u32(self.addr + 0xC, self.prev)

    def payload(self) -> int:
        return self.addr + HEAD


class Heap:
    """A faithful-enough mirror of the S-Boot arena for one emulator run."""

    def __init__(self, mem):
        self.mem = mem
        self.initialised = False
        self.blocks: dict[int, Block] = {}
        self.trace: list[str] = []

    def init_arena(self) -> None:
        """The first call to malloc_core builds this, at 0x23E070BC..0x23E07114."""
        if self.initialised:
            return
        head = Block(HEAD_SENTINEL, 0, 0, ARENA_BASE, ARENA_BASE)
        arena = Block(ARENA_BASE, ARENA_SIZE, 1, HEAD_SENTINEL, HEAD_SENTINEL)
        head.write_to(self.mem)
        arena.write_to(self.mem)
        self.mem.write_u8(HEAD_SENTINEL + 0x20, 1)     # the initialised flag
        self.blocks = {HEAD_SENTINEL: head, ARENA_BASE: arena}
        self.initialised = True
        self.trace.append(f"init arena {ARENA_BASE:#010x} size {ARENA_SIZE:#x}")

    def _walk(self):
        """Blocks on the list, in list order, starting after the head."""
        seen = set()
        cur = self.blocks[HEAD_SENTINEL].next
        while cur != HEAD_SENTINEL and cur in self.blocks and cur not in seen:
            seen.add(cur)
            yield self.blocks[cur]
            cur = self.blocks[cur].next

    def malloc(self, request: int) -> int | None:
        self.init_arena()
        need = (request + 0xF) & ~0xF

        # 0x23E07140..0x23E07184: first fit, then strictly better fits only.
        best = None
        for b in self._walk():
            if not b.free:
                continue
            if need > b.size:
                continue
            if best is None:
                best = b
            elif b.size < best.size:
                best = b

        if best is None:
            self.trace.append(f"malloc({request:#x}) FAILED")
            return None

        remainder = best.size - need
        if remainder < MIN_SPLIT:
            # 0x23E0719C..0x23E071A8: too small to split, take the whole block.
            best.free = 0
            best.write_to(self.mem)
            self.trace.append(f"malloc({request:#x}) -> {best.payload():#010x} "
                              f"(whole block, no split)")
            return best.payload()

        # 0x23E071B8..0x23E071E8: split. The tail becomes the returned block.
        new_addr = best.addr + remainder
        new = Block(new_addr, need, 0, best.next, best.addr)
        best.size = remainder - HEAD
        best.next = new_addr
        self.blocks[new_addr] = new
        after = self.blocks.get(new.next)
        if after is not None:
            after.prev = new_addr
            after.write_to(self.mem)
        best.write_to(self.mem)
        new.write_to(self.mem)
        self.trace.append(f"malloc({request:#x}) -> {new.payload():#010x} "
                          f"(split at {new_addr:#010x}, best keeps {best.size:#x})")
        return new.payload()

    def free(self, ptr: int) -> None:
        """0x23E07224: mark free, then coalesce with the neighbours.

        The marking and the forward-coalesce are read from the disassembly
        (`strb r2,[r0,#-0xc]` then `ldrb r2,[r3,#4]` on `[ptr-8]`). The backward
        step at 0x23E07240 reads `[r0,#-0x10]` after `subeq r0,r0,#0x10`, which
        does not reduce to a single defensible meaning from the bytes alone, so the
        order here is the standard one and is marked as such rather than presented
        as decoded. It affects where a freed block merges, not whether an overflow
        is detected.
        """
        addr = ptr - HEAD
        blk = self.blocks.get(addr)
        if blk is None:
            # free() on a pointer the arena does not know. On hardware this reads
            # whatever [ptr-8] holds and writes through it; that is the moment an
            # overflow becomes a controlled write.
            nxt = self.mem.read_u32(ptr - 8)
            self.trace.append(f"free({ptr:#010x}) UNKNOWN BLOCK, "
                              f"[ptr-8]={nxt:#010x} -- hardware would dereference it")
            raise UnknownBlock(ptr, nxt)

        blk.free = 1

        # forward: absorb the next block when it is free
        nxt = self.blocks.get(blk.next)
        if nxt is not None and nxt.free:
            blk.size += HEAD + nxt.size
            blk.next = nxt.next
            del self.blocks[nxt.addr]
            after = self.blocks.get(blk.next)
            if after is not None:
                after.prev = blk.addr

        # backward: absorb into the previous block when it is free -- "standard
        # order, not decoded", see the docstring
        prev = self.blocks.get(blk.prev)
        if prev is not None and prev is not blk and prev.free and prev.addr != HEAD_SENTINEL:
            prev.size += HEAD + blk.size
            prev.next = blk.next
            del self.blocks[blk.addr]
            after = self.blocks.get(prev.next)
            if after is not None:
                after.prev = prev.addr
            blk = prev

        blk.write_to(self.mem)
        self.trace.append(f"free({ptr:#010x}) ok")

    def dump(self) -> str:
        lines = [f"arena at {ARENA_BASE:#010x}:"]
        for b in self._walk():
            lines.append(f"  {b.addr:#010x} size {b.size:#08x} "
                         f"{'FREE' if b.free else 'used'}")
        return "\n".join(lines)


class UnknownBlock(Exception):
    def __init__(self, ptr, next_ptr):
        super().__init__(f"free() on {ptr:#010x}: [ptr-8] = {next_ptr:#010x}")
        self.ptr = ptr
        self.next_ptr = next_ptr
