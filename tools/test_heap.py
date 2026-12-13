#!/usr/bin/env python3
"""Invariant tests for tools/heap_model.py. No emulator needed."""
import struct
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from heap_model import Heap, Block, HEAD_SENTINEL, ARENA_BASE, ARENA_SIZE, HEAD, UnknownBlock

class FakeMem:
    def __init__(self):
        self.b = {}
    def write_u32(self, a, v): self.b[a] = v & 0xFFFFFFFF
    def write_u8(self, a, v): self.b[a] = v & 0xFF
    def read_u32(self, a): return self.b.get(a, 0)

def test_initial_arena():
    h = Heap(FakeMem()); h.init_arena()
    assert HEAD_SENTINEL in h.blocks and ARENA_BASE in h.blocks
    assert h.blocks[ARENA_BASE].size == ARENA_SIZE
    assert h.blocks[ARENA_BASE].free == 1
    print("  ok  arena starts as one free block of 0x1FFFF0")

def test_blocks_never_overlap():
    """The bug that cost three false conclusions in the emulator."""
    h = Heap(FakeMem()); h.init_arena()
    for r in (0x2c, 0x54, 0x700, 0x3f90, 0x510, 0x3010, 0x3010, 0x3010):
        h.malloc(r)
    spans = sorted((b.addr, b.addr + HEAD + b.size) for b in h._walk())
    for (a1, e1), (a2, e2) in zip(spans, spans[1:]):
        assert e1 <= a2, f"overlap: {a1:#x}..{e1:#x} vs {a2:#x}..{e2:#x}"
    print(f"  ok  {len(spans)} blocks, none overlap")

def test_carves_from_the_tail():
    """Not intuition: the disassembly puts the new block at best.addr+remainder."""
    h = Heap(FakeMem()); h.init_arena()
    p = h.malloc(0x30)
    assert p > ARENA_BASE + ARENA_SIZE // 2, "expected an allocation near the top"
    print(f"  ok  first allocation lands at the tail ({p:#010x})")

def test_whole_block_when_remainder_is_small():
    """0x23E0719C: a remainder of 0x1f or less is not split."""
    h = Heap(FakeMem()); h.init_arena()
    # shrink the arena so the remainder is exactly small
    h.blocks[ARENA_BASE].size = 0x100 + 0x10
    p = h.malloc(0x100)
    blk = h.blocks[p - HEAD]
    assert blk.size == 0x100 + 0x10, "expected the whole block, unsplit"
    print("  ok  a small remainder is not split")

def test_free_coalesces():
    h = Heap(FakeMem()); h.init_arena()
    before = h.blocks[ARENA_BASE].size
    a = h.malloc(0x100); b = h.malloc(0x100)
    h.free(b); h.free(a)
    free_count = sum(1 for x in h._walk() if x.free)
    assert free_count == 1, f"expected one coalesced free block, got {free_count}"
    print(f"  ok  two frees coalesce back to one free block (was {before:#x})")

def test_unknown_pointer_is_reported():
    """free() on a pointer the arena never issued is the overflow signature."""
    h = Heap(FakeMem()); h.init_arena()
    try:
        h.free(0xDEADBEE0)
    except UnknownBlock as e:
        print(f"  ok  unknown block reported: {e}")
        return
    raise AssertionError("expected UnknownBlock")

def test_arena_exhaustion_is_refused():
    """malloc_core returns 0 when nothing fits; the model must too, not overrun."""
    h = Heap(FakeMem()); h.init_arena()
    got = 0
    for _ in range(200):
        p = h.malloc(0x20000)
        if p is None:
            break
        got += 1
    assert got < 200, "expected exhaustion before 200 x 0x20000"
    assert h.malloc(0x20000) is None, "exhausted arena must return None"
    spans = sorted((b.addr, b.addr + HEAD + b.size) for b in h._walk())
    for (a1, e1), (a2, e2) in zip(spans, spans[1:]):
        assert e1 <= a2, "exhaustion left overlapping blocks"
    print(f"  ok  arena exhausts after {got} allocations, returns None, no overlap")

def test_free_then_malloc_reuses_space():
    h = Heap(FakeMem()); h.init_arena()
    a = h.malloc(0x1000); b = h.malloc(0x1000); c = h.malloc(0x1000)
    h.free(b); h.free(c)
    d = h.malloc(0x1800)
    assert d is not None, "freed space should be reusable"
    spans = sorted((x.addr, x.addr + HEAD + x.size) for x in h._walk())
    for (a1, e1), (a2, e2) in zip(spans, spans[1:]):
        assert e1 <= a2, "reuse produced an overlap"
    print("  ok  freed space is reused without overlap")

if __name__ == "__main__":
    print("heap_model invariants:")
    for fn in (test_initial_arena, test_blocks_never_overlap, test_carves_from_the_tail,
               test_whole_block_when_remainder_is_small, test_free_coalesces,
               test_unknown_pointer_is_reported, test_arena_exhaustion_is_refused,
               test_free_then_malloc_reuses_space):
        fn()
    print("all heap_model invariants hold")
