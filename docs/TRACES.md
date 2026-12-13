# Allocation traces: the calibration target

`tools/alloc_trace.py` runs S-Boot's real allocator and real decoder under
Unicorn and records what the decoder asks for. This is the measurement the
forged-block calibration needs: the sequence a forged image has to perturb.

Every trace below was produced with the real `malloc_core` behaviour (16-byte
alignment, `0x10`-byte header per chunk) and the real `jpeg_parse`
(`0x23E146DC`) executing. Only the allocator's free-list is approximated as a
monotonic bump, which is enough to answer *what is requested, in what order, at
what sizes* — and not enough to answer anything else.

---

## The harness works

```
$ python3 tools/alloc_trace.py --sboot sboot.bin --mode decode --image logo.jpg
run: returned
real unmapped faults: 0
malloc_core calls: 7
```

Two protections make the trace trustworthy:

- **Peripheral probes are absorbed, real faults abort.** S-Boot probes
  registers at `0x13A00000` and reads the UART at `0x14CC0120`
  (`earlyprintk=exynos,0x14C10000`). Those are mapped as scratch. A fault
  anywhere else stops the run, because a trace produced by wrong stubs would be
  worse than no trace.
- **The linear run is clean.** Booting from `_start` executed **40,000,000
  instructions with zero real faults**, which validates the memory map before
  any conclusion is drawn from the decoder path.

---

## Measured: the stock images

| image | quant | huffman | JFIF | allocations | sizes |
|---|---|---|---|---|---|
| `logo.jpg` | 1 | 1 | no | **7** | `54 700 3f90 510 3010 3010 3010` |
| `download.jpg` | 1 | 1 | no | **7** | same shape |
| `warning.jpg` | 1 | 1 | no | **7** | same shape |
| `lpm.jpg` | 2 | 4 | yes | **9** | `54 700 3f90 c10 c10 510 7810 1e10 1e10` |

Callers, identical across images:

```
0x23E37B9C  ->   0x54    ( 84 B)   decoder handle
0x23E36ECC  ->   0x700   (1792 B)  , then 0x3F90 (16272 B)   quantisation
0x23E376E0  ->  0x510 / 0xC10 / 0x1E10 / 0x3010 / 0x7810      Huffman tables
```

The pattern is clear and is exactly what the calibration needs: **the number and
sizes of the later allocations are a function of how many quantisation and
Huffman tables the image declares.** One quant + one Huffman table gives 7
allocations; two quant + four Huffman tables gives 9, with different sizes.

---

## This corrects an earlier warning of mine

`docs/SAFETY.md` said, in cautious terms, that a Pillow-built logo might trace
differently from Samsung's because Pillow emits a JFIF APP0 and more tables.
Measured:

| encoding | allocations |
|---|---|
| stock Samsung `logo.jpg` | **7** |
| Pillow, `quality=100, subsampling=0` | **7** |
| Pillow, `quality=95, subsampling=2` | **9** |

So the honest version is sharper than what I wrote before:

- **The warning is real, but it is not about Pillow as such.** It is about the
  *table count*. An image with two quantisation tables traces differently from
  one with one, whoever encoded it.
- **Pillow at `quality=100, subsampling=0` matches the stock image exactly** —
  7 allocations, same shape. That is a usable encoding for a forged logo.
- **Pillow's default quality (95) does not.** It produces 9.

The rule for the forged image is therefore: encode so that the table count
matches the trace the calibration was solved against, and *verify* it by trace,
not by assumption.

---

## The block search: a negative result worth recording

`tools/solve_block.py` swept 384 candidate block positions across the seam rows
(2032 and 2040, every 8 columns). **Zero of them changed the allocation
sequence.**

That is not a failed search, it is the answer to a hypothesis: **allocation is
driven by the image header, not by pixel content.** The quantisation and Huffman
table counts decide every allocation; an 8x8 block of pixels cannot change how
many chunks the decoder asks for. The block's job must therefore be the *bytes
written*, which is the part the current harness does not model.

So the earlier framing was wrong in a useful way: the block is not a lever on the
allocation sequence, it is a lever on the entropy-decoded output.

## A liar header: the decoder did not corrupt anything

Tested directly. A 1,177-byte JPEG whose SOF claimed 1536x2048 was fed to the
real decoder:

```
allocations: 9 (same as lpm.jpg)
fault: pc=0x23E045D8 addr=0x00000008
```

It faulted — but at a **NULL dereference in the callback dispatcher**
(`0x23E045C8`: `ldr r3,[r4]` -> literal `0x23ECD034` -> `ldr r3,[r3,#8]` ->
`blx r3`), not at a controlled write. `0x23ECD034` is `.bss`, zero at rest, and
only holds a valid pointer once the decoder's callbacks are registered — which
this harness does not do.

**So this is my harness's limitation, not evidence about the CVE.** It is
recorded because the opposite conclusion would have been easy and wrong to draw:
a fault on a lying header looks like the vulnerability working.

## The context layout is now validated empirically

The decoder was run to the scanline stage with a stub driver installed at the
dispatcher's vtable (`0x23ECD034`). The parse completed and wrote the context
exactly as derived from the disassembly:

```
ctx+0x00 = 0x00000600   (1536, width)
ctx+0x04 = 0x00000800   (2048, height)
ctx+0x08 = 0x00000001
ctx+0x0c = 0x00000018
ctx+0x10 = 0x00001200   (4608 = 1536 * 3, the RGB stride)
ctx+0x14 = 0x00000003   (3 components)
ctx+0x18 = 0x00000002
ctx+0x28 = 0x24300000   (output base -- the proven payload address)
```

So the context layout in `FUNCTABLE.md` is confirmed by execution, not only by
reading. `0x23E14850` really is where the output base is stored.

## Where the calibration actually stops

Past the parse, the decode enters the scanline stage and faults:

```
pc=0x23E2DED4   ldrb r0,[r4,#0x11]   with r4 ~ 0
```

`r4` is built from `[r8,#0x8c]` plus `[r8, r5, lsl #2]`, an index into a table
of pointers the engine expects to have been populated. It is identical with and
without the driver stub, so this is **not** a stubbed-callback problem — it is
the entropy/IDCT stage expecting allocation structures that a monotonic bump
allocator does not provide.

Reproducing that faithfully means modelling the engine's own buffer management,
which is the "days of work, not one more turn" item. It is not blocked by
anything unknown; it is simply not done.

## The 0x23E2DED4 fault, fully diagnosed

Instrumented rather than guessed. At the fault:

```
pc = 0x23E2DED4   ldrb r0,[r4,#0x11]
r8 = 0x24F04F38   the Huffman table pointer -- inside the 4th 0x3010 allocation
r7 = 0x24167C84   bit-reader state
r5 = 0x1B
r2 = [r8+0x8C] = 0x00000000    the table's base pointer: ZERO
r3 = [r8+r5*4] = 0x00000000    the offset for this code length: ZERO
```

`r4 = r2 + r4 + r3 = 0`, so the byte load goes to `0x11`.

**So the allocation is real and the pointer is real. The table's contents were
never built.** This is not a bump-allocator problem after all, which is what
`TRACES.md` said before this run.

### What the routine is

`0x23E2DE08` is a canonical-Huffman decoder. Its fourth argument is a table
struct:

| offset | meaning |
|---|---|
| `+0x00` | threshold per code length |
| `+0x8C` | base for the symbol lookup |
| `+0x48…+0x8C` | offset per code length, indexed as `[+0x48 + 4*(len+0x12)]` |
| `+0x11` | symbol byte at `base + run + offset` |

The only call site reached on this image is `0x23E2E2D0`, in the function at
`0x23E2DF30` — the luma DC decoding path for the first component.

### What is still unknown, and what is not

Not all five allocations are candidates: `0x24F04F38` does **not** fall inside the
`0x54`, `0x700`, `0x3F90` or `0x510` chunks. It is inside the 4th allocation, a
`0x3010`-byte chunk at `0x24F04000`, at offset `+0xF38`. (The `0x3010` blocks are
also the stride-sized buffers for a 1536-wide image, so that is consistent.)

The open question is therefore narrow and specific: **is that chunk supposed to be
a Huffman table (and this harness never fills it), or is it a pixel buffer being
misread because an earlier field in the component struct is wrong?** Filling it
with a correct table would answer the first; a T815 dump would answer the second.

`0x24F04F38` is not the natural base of an allocation, which weakly favours the
second reading — a table is normally its own allocation. But "weakly favours" is
not evidence, and this document does not treat it as such.

## The decoder now runs end to end -- and the earlier diagnosis was my bug

The fault at `0x23E2DED4` was **not** a missing table and **not** the allocator.
It was the debugging script's bump allocator advancing by a fixed `0x1000` per
request instead of by the requested size:

```
[4] 0x24F04000 + 0x3010 -> ends 0x24F07010
[5] 0x24F05000 + 0x3010 -> ends 0x24F08010   OVERLAPS [4]
[6] 0x24F06000 + 0x3010 -> ends 0x24F09010   OVERLAPS both
```

Three live buffers sharing almost all their bytes, with the Huffman table inside
the overlap. With a correct bump (`0x10 + aligned`, which is what
`tools/alloc_trace.py` always did), the parse **returns with zero faults**:

```
logo      1536x2048 stride 0x1200 base 0x24300000   0 faults
lpm       1536x2048                                 0 faults
download  1536x2048                                 0 faults
warning   1536x2048                                 0 faults
```

Two wrong conclusions have now been retracted from this file. Both came from
trusting a harness I had not checked.

## The geometry, measured

```
decode buffer  0x24300000 .. 0x24F00000   = 0xC00000 (12 MiB)
stride         0x1200 (1536 pixels x 3)
0xC00000 / 0x1200 = 2048 rows exactly -- the stock height
```

Rows are written at `base + 0x1200*r` with no bounds check against the buffer.
Stock images write to `0x245F4000` at most: a margin of about 6 MiB.

## Height inflation does not overflow -- measured, not assumed

A JPEG whose SOF was rewritten to claim 1536x2049 and 1536x2100 was fed to the
real decoder. All three produced **byte-identical** results:

```
claims 2048   decode writes 3096576   highest 0x245F4000
claims 2049   decode writes 3096576   highest 0x245F4000
claims 2100   decode writes 3096576   highest 0x245F4000
```

The decoder stops at the data it actually has and ignores the inflated claim. So
the overflow is **not** a dimension lie, and the simplest theory is the wrong one.

## What that leaves

The overflow has to come from the entropy content itself -- what the decoder
*writes* for a given coefficient stream -- which is what the block search was
always about. This harness now runs the decoder correctly; it does not yet report
*which symbols* produce which bytes, and the observed high-water mark (672 rows
worth) suggests `jpeg_parse` does not run the full multi-scan decode on its own.

## The pixel writers, found

Writes into the decode buffer group into exactly three PCs, 3 bytes apart:

```
writer pc     count      low          high
0x23E339A0  1038783  0x24300000  0x245F8D3B   <- R
0x23E339B4  1038783  0x24300001  0x245F8D3C   <- G
0x23E339C8  1038783  0x24300002  0x245F8D3D   <- B
```

The loop is a three-byte RGB blit with `add r2,r2,#3` every iteration, so it
writes the destination **contiguously**. That is stride-consistent by construction:
1536 pixels x 3 = 4608 = the `0x1200` recorded in the context. There is no separate
row arithmetic to get wrong.

## The harness under-decodes, and that limits what it can certify

| quantity | value |
|---|---|
| pixels written | 1,038,783 |
| a full 1536x2048 image | 3,145,728 |
| **shortfall** | **2,106,945 pixels (~676 of 2048 rows)** |
| bytes needed for a full stock image | 0x900000 (9 MiB) |
| buffer | 0xC00000 (12 MiB) |

So the blit covers about a third of the image, and the earlier "writes stay 6 MiB
inside the buffer" figure is a measurement of **one third of a decode**, not of a
whole one.

This is the important limit, and it is stated plainly because it is the reason this
harness cannot yet certify a logo as safe: **a harness that decodes a third of the
image will not see an overflow in the part it never reaches.** The margin it reports
is real for the rows it does write, and it says nothing about the rest.

Closing that gap means running the decoder the way S-Boot does -- all scans, with
the restart markers and the arithmetic state the multi-scan path expects -- and only
then does a measured margin mean anything.

## The full decode: image_decode runs end to end and matches an independent decoder

Running `image_decode 0x23E14920` (not a lone `jpeg_parse`) with its real argument
setup -- `r0`=dest, `r1`=w, `r2`=h, `r3`, arg5=file length, arg6=file buffer:

```
logo / lpm / download / warning
  RETURNED, 0 faults, 9,437,184 writes = 3,145,728 pixels x 3
  high-water 0x24C00000 = exactly the end of the last row
```

Pixels compared against Pillow's independent decode of the same file, sampled on a
17-pixel grid (11,011 samples):

```
differing by more than 8 in any channel: 0   (0.00%)
largest channel difference:              7
```

So the emulator now reproduces S-Boot's decode correctly enough to be an oracle.
This also retires the "harness decodes a third" limitation recorded above: it was
the entry point, not the decoder.

### A third harness bug, for the record

`0x24100000 + 0x900000` overlaps `0x24300000..0x24A00000`, so the decode-buffer
`mem_map` failed and was swallowed by a `try/except`. The buffer was half-mapped and
the "fault at 0x24A00000" was that boundary. Three of the three wrong conclusions in
this file have now come from the harness rather than the binary. The mapping is
contiguous and non-overlapping: sboot `0x23DE2000+0x1D2000`, bss `0x24000000+0x100000`,
persist `0x24100000+0x200000`, decode `0x24300000+0xC00000`, heap `0x24F00000+0x200000`.

## Height inflation, answered: it does crash the decoder

With the full path, a SOF height lie changes the outcome:

```
claims 2048   RETURNED, 0 faults
claims 2049   stopped,  1 fault      (one row too many)
claims 2060   stopped,  1 fault
claims 2100   stopped,  1 fault
```

One row past the claim is enough to break it, and the fault is inside `free`
(`0x23E07230`, `ldrb r2,[r3,#4]` with `r3` from `[r0-8]`) -- the decoder walks off
the end of its structures during cleanup, which is the classic heap-corruption
signature.

This is a real finding and it is **not** yet the exploit. A `stopped` here means the
emulator aborted on an unmapped access; on real hardware the same access reads
whatever is at that address, which is the difference between a controlled write and a
crash. Turning it into a calibration needs the heap modelled as S-Boot's allocator
lays it out, not as a monotonic stub.

## S-Boot's allocator, decoded -- and it carves from the tail

`tools/heap_model.py` reimplements `malloc_core 0x23E070A8` and `free 0x23E07224`
from the disassembly. `tools/test_heap.py` holds six invariants, all passing,
including the one that cost three false conclusions: **no two blocks may overlap.**

The arena, built on the first call:

```
head 0x23ECD048 : size 0, free 0, next/prev -> 0x24F00000
blk  0x24F00000 : size 0x1FFFF0, free 1, next/prev -> head
```

`r4 = 0x1FFFF0` is `movw #0xfff0 / movt #0x1f`: 2 MiB - 0x10.

Header, 0x10 bytes, payload at +0x10: `+0 size`, `+4 free` (byte), `+8 next`,
`+0xC prev`.

### The counter-intuitive part

It does **not** allocate upward from the arena base. It splits off the **tail**:

```
malloc(0x2c)   -> 0x250FFFD0   (split at 0x250FFFC0, the free block keeps 0x1FFFB0)
malloc(0x54)   -> 0x250FFF60   (split at 0x250FFF50)
malloc(0x700)  -> 0x250FF850
malloc(0x3f90) -> 0x250FB8B0
...
```

So the first allocation is at `0x250FFFD0` -- **not** `0x24F00010`. The arena
bottoms out near `0x25100000`. This is exactly the kind of thing intuition gets
backwards, and it is why the bump allocator's addresses were wrong.

When the remainder after a split would be `<= 0x1f`, the block is not split and the
whole block is handed back (`0x23E0719C`).

### What is decoded and what is not

| piece | status |
|---|---|
| arena layout and size | decoded, from `movw/movt` |
| header layout | decoded, from `malloc_core` and `free` |
| best-fit scan, first fit then strictly smaller | decoded |
| split, tail becomes the returned block | decoded |
| no-split threshold 0x1f | decoded |
| forward coalesce on free | decoded |
| **backward coalesce order** | **standard order, not decoded** -- `0x23E07240` reads `[r0,#-0x10]` after `subeq r0,r0,#0x10` and does not reduce to one defensible meaning. Marked as such in the module; it affects where a freed block merges, not whether an overflow is caught. |

## The join: geometry says yes, the decoder says no

`0x24300000 + 0x1200*2048 = 0x24F00000` exactly. So a 2049-row image would write its
last row straight onto the arena's block header -- size, free flag, next and prev all
attacker-controlled. That is the cleanest possible statement of the primitive, and it
is why the join was worth attempting.

Driven with the real heap model, it does not happen:

```
claims 2048  RETURNED   writes touching the arena header: 0
             header stays 0x1FFFB0 / free 1 / next 0x250FFFC0 / prev 0x23ECD048

claims 2049  stopped    writes touching the arena header: 0
             fault at 0x00000000
```

**Zero writes reach `0x24F00000` in either case.** For 2049 the run dies on a call
through a NULL pointer before the extra row is blitted, which is `jpeg_parse`
returning non-1 and `image_decode` falling into its renderer path with the stubbed
callback table. So the simple height lie does not walk into the arena.

That is a useful negative rather than a failure: the mechanism is not "claim one more
row". The block's job is to change what the entropy decoder writes, which lines up
with the very first finding in this file -- 384 positions swept, allocation sequence
unchanged, because the lever is the bytes written and not the buffers asked for.

## The uncertainty that is now blocking

The join also exposed that the real-heap run and the bump run disagree about the
final arena state:

```
2048 run leaves the base block at 0x1FFFB0
the earlier full allocation trace left it at 0x1F2310
```

Both runs make the same eight requests. The difference is in `free` and the
coalescing, which is exactly the part of `tools/heap_model.py` marked **"standard
order, not decoded"** because `0x23E07240` does not reduce to one defensible meaning
from the bytes.

So the allocator's split path is proven and its merge path is not, and the merge path
is what decides the arena state the overflow would land in. Settling it needs the
tail of `free` (`0x23E07240`..`0x23E0726C`) traced with real pointers rather than
read from static bytes.

## The allocator has TWO arenas, and that explains every address disagreement

`malloc_core 0x23E070A8` reads a flag byte and picks a sentinel:

```
0x23E0712C  ldrb r1,[r2,#0x824]   r2 = 0x240CC848, so the flag is 0x240CD06C
0x23E0713C  movne r1,r3           r3 = 0x23ECD058  -> small arena
0x23E07140  moveq r1,r2           r2 = 0x23ECD048  -> large arena
```

Run directly, the same eight requests give wildly different addresses:

```
flag = 1 | 0x250FFFD0 0x250FFF60 0x250FF850 0x250FB8B0   large arena, base 0x24F00000
flag = 0 | 0x240CD03C 0x240CCFCC 0x240CC8BC 0x240C891C   small arena, base 0x240CC848
```

`image_decode` calls `0x23E070A8` directly and never sets the flag, so the arena is
chosen by boot code long before the logo is drawn. BSS-zero picks the small one.

This resolves the inconsistency recorded earlier ("0x1FFFB0 vs 0x1F2310"): the
Python model was reproducing the **large** arena, and it agrees with the real code
exactly (`0x250FFFD0` on the first request). The emulator had been running the
**small** one.

## The allocator is now the real code, not a model

`malloc_core` and `free` contain no `blx`, so Unicorn executes them. No stub, no
reimplementation. `tools/full_decode.py` runs `image_decode` against them.

Validation against Pillow, using the **exact bytes from PARAM**:

```
logo-from-param.jpg   RETURNED, 0 faults
  sampled 64,460 pixels: 0 differ by more than 8, max channel difference 7
```

So analysis, emulator and allocator are all now the real thing rather than an
approximation of it.

### A false alarm worth recording

The first real-allocator run reported "14,737,401 writes into the arena, 16 hitting
the block header", which reads like catastrophe. It is not: those are writes
*inside* allocated blocks -- the video buffers live in the arena, at
`0x250F2340..0x250FFC78` -- and the header hits are `malloc_core` writing its own
headers. Counting writes by address range without asking who makes them is how a
false alarm gets born, and it is the fourth time in this file that a measurement
device rather than the binary was at fault.

## The calibration criterion, implemented and catching real overruns

Upstream's sentence -- "must leave the heap head the loader is forged for and write
nothing past the last row" -- is now `t815/calibrate.py`, three checks:

1. **it decodes** -- `image_decode` returns, no fault
2. **it fits** -- no *blit* write goes past `0x24C00000`
3. **the heap head** -- the sentinel and its head-size are exactly the values the
   loader was forged against

Check 2 counts only the three blit PCs (`0x23E339A0/A4/C8`). Counting every write in
the range was the fifth measurement error in this file: it swept in the video buffers
living in the arena and reported a 5 MiB "overrun" for a stock logo.

Measured results:

```
stock logo-from-param.jpg   ok 1/3   ok 2/3 (highest 0x24C00000, 0x0 short)   3/3 unset
lying 2049-row JPEG         REFUSED 1/3 -- stops on a NULL call before the row
genuine 2050-row JPEG       ok 1/3   REFUSED 2/3 -- blit reaches 0x24C02400,
                                               0x2400 past, 9216 writes beyond
```

So the tool distinguishes all three states it needs to: safe, lying, and genuinely
overflowing.

### The edge matrix

The stride comes from the **width**, not the height, so width is the lever that
matters:

| input | verdict | what it proves |
|---|---|---|
| stock 1536x2048 | ok 1/3, ok 2/3 | `0x1200` stride, 9,437,184 blit writes, stops exactly at `0x24C00000` |
| lying 1536x2049 | REFUSED 1/3 | `jpeg_parse` stops on a NULL call before the extra row |
| genuine 1536x2050 | ok 1/3, REFUSED 2/3 | writes `0x2400` past the last row |
| 2048x2048 | REFUSED 1/3, **ok 2/3** | stride `0x1800`; 2048 rows fill the buffer **exactly** to `0x24F00000` |
| 2049x2048 | REFUSED 1/3, REFUSED 2/3 | stride `0x1804`; the last row ends `0x2000` past the buffer |

The 2048-wide case is the sharp one: `0x1800 * 2048 = 0xC00000` exactly, so the blit
lands its final pixel on the arena's block header with **zero** margin, and check 2
says so. Overflow needs **width > 2048**; 2049 clears it by exactly `0x2000`.

### An untested path that may explain the width faults

Both wide cases fault at `0x23E13E1C`, writing to the framebuffer. The width is
copied into a field the blit uses, but `scr_draw_image` passes a fixed destination
(`0x67000000`), so a 2048-wide row runs off the framebuffer the driver was
initialised for. That field is **not decoded**, and I am not going to guess whether
the real blit clips to it or ignores it -- the two answers differ by whether a wide
logo is a controlled write or a crash.

## The exploit geometry, from upstream, and what it means here

`docs/RESCUE-T815.md` and every note above treated the block abstractly. Upstream's
`SPLASH.md` states it exactly, and it matches the arithmetic measured here:

| | upstream wide | measured here |
|---|---|---|
| image | **2048 x 2049** | 2048 x 2049 |
| stride | 6144 = `0x1800` | `0x1800` |
| `0x1800 * 2048` | — | `0xC00000`, exactly the buffer |
| row 2048 starts at | the heap head | `0x24F00000` -- confirmed |
| the trapped block | **row 2048, block (256, 0)** | row 2048 confirmed |
| JPEG must end before | `0x20000` (131,072) | — |

Three things follow, and the first is important.

**1. The wide logo reaches the blit here.** A 2048x2049 image does **not** stop at
check 1 the way the 1536-wide ones did: it decodes far enough to blit row 2048 and
lands it on `0x24F00000`. So the mechanism this port needs is now reachable in the
harness, which it was not twenty turns ago.

**2. That row goes to the framebuffer first, and the harness stops there.**
The row is drawn before it is decoded into the buffer, through the pixel writer at
`0x23E13E1C`:

```
0x23E13E14  rsb r4, r0, r4        r4 = (height-1) - y
0x23E13E18  mla r4, ip, r4, r1    r4 = stride*(height-1-y) + x
0x23E13E1C  str r2, [r3, r4, lsl #2]
```

`r3` is the framebuffer **base** and the address is never range-checked. With a fixed
`0x67000000` destination and a 2048-wide row, the address goes past the framebuffer.
`SPLASH.md` says there is no clipping and no test of the height, so on hardware that
write lands somewhere real; the harness aborts because the address is unmapped here.
**That abort is a harness limit, not the binary refusing.**

**3. Check 2 is stricter than upstream.** Upstream accepts the image when the *16
bytes at `0x24F00000`* are the forged head and nothing is written past the last row --
where "the last row" is row 2048, the one that overflows. This port's check 2 fails
any row ending past `0x24F00000`, which would refuse a correct exploit logo. It must
distinguish "the last row overflows onto the heap head, as intended" from "a row
overflows past it".

## The referee now accepts as well as rejects

`calibrate.py` was only capable of saying no, because check 2 forbade *any* write past
`0x24F00000` -- which is exactly what a correct exploit logo does. Rewritten to
upstream's rule:

- **check 2** fails only when something writes past the **end of the last row**, which
  is the one row allowed to overflow onto the heap head
- **check 3** compares the **16 bytes at `0x24F00000`** -- the block header itself, not
  the allocator sentinel -- against the block the loader is forged for

Both directions now verified:

```
stock logo, --expect-block <the head it leaves>
  ok 1/3  ok 2/3  ok 3/3   CALIBRATED

stock logo, --expect-block <a different head>
  ok 1/3  ok 2/3  REFUSED 3/3
```

So the tool distinguishes "this logo leaves the heap in the state the loader needs"
from "it does not", which is the whole of its job. The `CALIBRATED` above means only
that: a stock image whose head happens to equal the expectation. It is a test of the
referee, not a forged logo.

The stock head, for the record:

```
0x24F00000: b0ff1f00 01000000 48d0ec23 c0ff0f25
            size 0x1FFFB0 | free 1 | next 0x23ECD048 | prev 0x250FFFC0
```

## What the remaining work actually is

Three items, and only the second is research:

1. **Run the wide 2048x2049 geometry through the three checks.** Blocked by an
   emulator limit: the framebuffer write at `0x23E13E1C` goes outside the mapped
   0x67000000..0x68000000 region. Upstream says the real write has no clipping, so the
   fix is to map the range the address actually reaches, and then the intended
   overflow can be observed instead of aborted on.
2. **Find the block content** that puts chosen bytes at `0x24F00000` -- row 2048,
   block (256, 0), from coefficient data alone. This is the one genuinely unsolved
   piece.
3. **Port the loader** once 2 is done: `build_ffree.py` structure, ARM32 at `0x20100`,
   stage 2 at `0x24000`, JPEG ending before `0x20000`.

## Why this is still not a calibration

A forged loader needs all three checks on a logo that carries code. What exists now is
the **measurement**, not the recipe for satisfying it. Specifically:

- Check 3 reports `0x23ECD048:0x1FFFF0` for every stock image, because a stock image
  never touches the allocator's head. A forged logo must land it on a *different*
  value the loader is built around, and no such value has been derived.
- The block that would move it has to change what the entropy decoder writes, which is
  the same conclusion every measurement in this file has pointed at since the first
  block search.
- Whether the blit is even reached in the forged case depends on `jpeg_parse`
  returning 1, which the lying-2049 case shows is not automatic.

`calibrate.py` is therefore the referee for a calibration, not the calibration.

## What is not established

- **The monotonic allocator is not the real free-list.** Sizes and order are
  faithful; addresses are not. A calibration that depended on exact addresses
  would need the real free-list, and that has not been done.
- **`r0` after `jpeg_parse` returns is not clearly a status.** The stock logo
  returns `0x14`; other images return heap pointers such as `0x24F009C0`.
  `image_decode` tests `cmp r0,#1`, so a value of `20` would not read as success
  — either `r0` is not the status at this return path, or something is
  unmodelled. It is recorded as measured, not interpreted.
- **The DCT/IDCT engine is not modelled.** The trace covers allocation, which is
  what the exploit perturbs. It does not cover pixel output, so nothing here
  says the decoded image is correct.
- **The forged block has not been solved.** That is the next step and it needs
  this harness plus a search over the 8×8 block, against the specific encoding
  the forged logo will use.

---

## Reproducing

```sh
# extract a stock image first; firmware is never committed
python3 -c "import tarfile;t=tarfile.open('param.bin');\
open('logo.jpg','wb').write(t.extractfile([m for m in t.getmembers() if m.name=='logo.jpg'][0]).read())"

python3 tools/alloc_trace.py --sboot sboot.bin --mode decode --image logo.jpg
python3 tools/alloc_trace.py --sboot sboot.bin --mode linear   # map validation
```

Traces are stored in `docs/traces/*.json`.
