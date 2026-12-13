# The T815 function table: what is proven, and what is not

The payload needs eleven S-Boot routines. **Six are now established**, all of
them by direct structural evidence rather than by proximity to the T810 table.
Five remain open, and they are the ones that matter for booting a kernel.

Target: `sboot.bin` from `T815N0KOS2CTJ3`, SHA-256
`97cd00e2…d36162`, runtime base `0x23DE2000`.

---

## Method

Copying the T810 table is unsafe — its shifts scatter from `-0x1CC` to `+0xC4`
because the T815 is a different compile. So everything below is derived from the
T815 instruction stream, by techniques in increasing strength:

1. **String reference** — an `ldr rX,[pc,#imm]` whose literal is a known string.
2. **Call-graph shape** — count distinct `bl` callers and their spread.
3. **Call-site argument inspection** — walk back from each call site to see what
   `r0` was loaded with.
4. **Full disassembly** — read the function and identify it from what it does.

Technique 4 is what settled the allocator, and technique 3 is what settled
`printf`.

---

## Proven

### The allocator, in full

This is the most important result: the T815's allocator is now completely mapped
and self-consistent.

| routine | address | what it is |
|---|---|---|
| heap init | `0x23E06E68` | initialises heap, seeds PRNG, registers callbacks |
| **core allocator** | **`0x23E070A8`** | the actual allocation |
| **`malloc`** | **`0x23E07200`** | lock wrapper around the core |
| **`free`** | **`0x23E07224`** | block coalescing |
| get heap global | `0x23E072A8` | `return 0x240CD070` |
| set heap global | `0x23E072B4` | `[0x240CD070+0x2c] = r0`, `[+0x30] = r1` |

**How the core was identified (`0x23E070A8`).** Three independent tells:

```
0x23e0711c  add   ip, r0, #0xf
0x23e07124  bic   ip, ip, #0xf        ; align request to 16 bytes
0x23e07198  rsb   r2, ip, r2          ; remainder after this chunk
0x23e0719c  cmp   r2, #0x1f           ; split only if remainder > 0x1f
0x23e071b8  str   ip, [r0, r2]!       ; carve the split
0x23e071ac  add   r0, r0, #0x10       ; return chunk + 16-byte header
```

and the free-list walk is a textbook first-fit with best-fit refinement:

```
0x23e07158  ldr   r2, [r3]            ; this chunk's size
0x23e0715c  cmp   ip, r2              ; big enough?
0x23e07160  bhi   #0x23e0717c         ; no -> next
0x23e07164  cmp   r0, #0
0x23e07168  moveq r0, r3              ; first fit
0x23e07170  ldr   r4, [r0]
0x23e07174  cmp   r2, r4
0x23e07178  movlo r0, r3              ; a smaller one fits better
```

**How `malloc` was proved to be the wrapper for that core.** Both read and write
the *same* heap lock byte:

```
0x23e07204  movw  r4, #0xc848
0x23e07208  movt  r4, #0x240c         ; r4 = 0x240CC848
0x23e07210  strb  r3, [r4, #0x824]    ; set   lock at 0x240CD06C
0x23e07214  bl    #0x23e070a8         ; -> core
0x23e0721c  strb  r3, [r4, #0x824]    ; clear lock

0x23e07118  ldr   r2, [pc, #0xd8]     ; literal 0x240CC848
0x23e0712c  ldrb  r1, [r2, #0x824]    ; read  same lock
0x23e07134  cmp   r1, #1
0x23e07138  movne r1, r3              ; unlocked -> use r3
0x23e0713c  moveq r1, r2              ; locked   -> use r2 (= r3 - 0x10)
```

`0x240CC848 + 0x824 = 0x240CD06C`. One byte, two functions, one allocator.

**`free` (`0x23E07224`).** Loads the header at `r0-8`, marks the block free via
`strb r2,[r0,#-0xc]`, tests the neighbour flag `ldrb r2,[r3,#4]`, then coalesces
in both directions with `ldmdb r0,{r2,r3}` / `str r2,[r3,#8]` and finishes with
`ldr r0,[r0,#-8]`. There is no ambiguity about what this is.

> **Correction to an earlier result.** There is **no separate `malloc_large`** on
> the T815. The T810 has a `malloc`/`malloc_large` pair; this build has a single
> core that handles every size. The earlier table, which listed
> `malloc_large = 0x23E07350`, was wrong — that address is inside a *command
> dispatcher*, not an allocator.

### `printf` = `0x23E05848`

```
distinct caller functions   261        (next busiest address: 73)
caller spread               0x529B4    (the entire image)
call sites                  1151
sites loading r0 from a
  string-region pointer     978        (84%)
```

Formats actually passed at those sites: `'%s: passed.(%d)\n'`,
`'%s 0x%08x %d@0x%08x, %d@%08x\n'`, `'Kernel Image\n'`,
`' This is a non-secure chip. Skip.\n'`. An address receiving 978 format-string
pointers from 261 callers is a varargs formatter. Position played no part: the
T810 hypothesis was `0x23E05928`, a *different* address — and my earlier
position-first ranking had picked a third one, `0x23E05920`. Both were wrong.

---

## A wrong answer, caught

`0x23E072CC` sits in the allocator region, is called from 13 sites, and my
ranking assigned `malloc`, `malloc_large` **and** `free` to it. All three were
wrong. Disassembly shows:

```
0x23e072e0  bl    #0x23e04340         ; read a 0x400-byte record
0x23e072f4  bl    #0x23e05848         ; printf it
0x23e072fc  cmp   r5, #0x64           ; 'd'
0x23e07300  beq   #0x23e07340
0x23e07304  cmp   r5, #0x65           ; 'e'
0x23e07308  beq   #0x23e0741c
0x23e0730c  cmp   r5, #0x66           ; 'f'
...
```

It is a command dispatcher, roughly 1.6 MB in span. Three functions collapsing
onto one address was the visible symptom; reading the code is what caught it.
This is why no entry below is filled in on ranking alone.

---

## Open — not guessed

| function | state |
|---|---|
| `boot` | **open** — two contradictory candidates (`0x23E011EC` logs `'Kernel Image\n'`; `0x23E069C4` has 32 callers) |
| `load_file` | **open** — no printf site with a matching string |
| `find_part_by_name` | **open** — 18 callers, spread `0x24010`, suggestive only |
| `load_logo` | **open** — 4 callers, weak |
| `jpeg_wrapper` | **open** — 16 callers, unseparated |
| `decode_and_draw` | **open** — same candidate as above |
| `put_pixel` | **open** — 3 callers, weak |

**Why this matters more than completeness.** A wrong `bl` target does not raise
an error, it hangs — and a hang before the hand-back is the unrecoverable case
on a device with no console and no download mode. The allocator was worth
solving properly precisely because it is the one the payload *must* call to
build its own state; getting it wrong would guarantee failure.

---

## Also established

The `androidboot.*` property strings at `0x23E4A50C`–`0x23E4A648` are a
**contiguous pointer table**, not a literal pool. No function loads them
individually; they are indexed at runtime. That is why 19 of 20 string anchors
failed — a property of the code, not of the tooling.

---

## What would finish this

1. **Anchor `boot` from the payload's own requirement.** The payload must hand
   back with a specific register state (`r5`, the `boot` entry cell). Whichever
   candidate accepts that state is the right one, and it is testable in Unicorn.
2. **Emulate.** `unicorn` 2.1.4 is installed. Map S-Boot's regions, call each
   candidate with benign arguments, require a clean return. Needs an eMMC/PMIC
   model to be faithful — that is the bulk of what the reference ports did.
3. **Anchor the JPEG path.** `jpeg_wrapper` / `decode_and_draw` / `put_pixel`
   come as a group; finding one gives the others by call structure.

```
status:  6 of 11 established, 5 open
layout:  proven (docs/FINDINGS.md)
JPEG calibration: open
hardware validation: requires a PC
```
