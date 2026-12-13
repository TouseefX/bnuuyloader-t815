# The T815 function table: what is proven, and what is not

This replaces section 2 of `FINDINGS.md`'s open question with a real result — a
partial one. Read the confidence column honestly: **two functions of the eleven
the payload needs are established.** That is progress, not completion.

Target: `sboot.bin` from `T815N0KOS2CTJ3`, SHA-256
`97cd00e2…d36162`, runtime base `0x23DE2000`.

---

## Method

Copying the T810 table is unsafe — its shifts scatter from `-0x1CC` to `+0xC4`
because the T815 is a different compile. So every address below is derived from
the T815 instruction stream itself, by three techniques in increasing strength:

1. **String reference.** An `ldr rX,[pc,#imm]` whose literal is a known string's
   address identifies the function containing it. Works, but only reaches code
   that loads addresses directly rather than via a table.
2. **Call-graph shape.** Count the distinct functions that `bl` into a target,
   and how far apart they sit. A libc helper is called from everywhere; a leaf
   is called from one place. This needed no hypotheses at all.
3. **Call-site argument inspection.** For each call site of a candidate, walk
   backwards to see what `r0` was loaded with. If `r0` is a format string, the
   callee is a printf-family routine. This is conclusive.

The third technique is what actually settled `printf`.

---

## Proven

### `printf` = `0x23E05848`

```
distinct caller functions   261        (next busiest address: 73)
caller spread               0x529B4    (the entire image)
call sites                  1151
sites loading r0 from a
  string-region pointer     978        (84%)
```

Sample format strings actually passed at those sites:

```
'%s 0x%08x %d@0x%08x, %d@0x%08x\n'
'%s: passed.(%d)\n'
'Kernel Image\n'
' This is a non-secure chip. Skip.\n'
' BL1 from SD CARD\n'
```

An address that receives 978 format-string pointers from 261 different callers
is a varargs formatter. Nothing else in S-Boot has that shape. **Position played
no part in this identification** — the T810 hypothesis was `0x23E05928`, a
*different* address that my earlier position-first ranking had picked.

### `malloc` = `0x23E07200`

```
distinct caller functions   13
caller spread               0x15BE0
```

Callers reach it from the eMMC layer (`0x23E16xxx`, `0x23E17xxx`), the
allocation/UI path (`0x23E1Cxxx`) and the block just above the allocator itself
(`0x23E072CC`). That distribution matches a general allocator.

---

## Open — and why they are not guessed

| function | state | what went wrong |
|---|---|---|
| `malloc_large` | **open** | In T810 it sits `0x24` bytes from `free`, both adjacent to `malloc`. The three have not been separated here. |
| `free` | **open** | as above |
| `boot` | **open** | The T815 logs `'Kernel Image\n'` and `'%s: Warm Reset booting!!!\n'` via printf from `0x23E011EC` and `0x23E02994` — but a 32-caller function at `0x23E069C4` is also plausibly boot-related. Contradictory evidence; not resolved. |
| `load_file` | **open** | No printf call site with a matching string was found. |
| `find_part_by_name` | **open** | Its `18 callers, spread 0x24010` is suggestive but not conclusive. |
| `load_logo` | **open** | `4 callers` is weak. |
| `jpeg_wrapper` | **open** | `16 callers, spread 0x1F61C` — plausible but unseparated from `decode_and_draw`. |
| `decode_and_draw` | **open** | Collapsed onto the same candidate as `jpeg_wrapper`. |
| `put_pixel` | **open** | `3 callers` is weak. |

**Why not just take the best candidate for each?** Because for `malloc_large`,
`free` and `malloc` my ranking returned the *same address three times*. That is
a visible failure, and the invisibility of the same failure elsewhere is exactly
what would brick the device: a wrong `bl` target in the payload does not raise an
error, it hangs — and a hang before the hand-back is the unrecoverable case.

---

## Also established

The string-anchoring attempt produced one genuinely useful negative: the
`androidboot.*` property addresses at `0x23E4A50C`–`0x23E4A648` are a
**contiguous pointer table**, not a literal pool. No function loads them
individually; they are indexed at runtime. So table-driven strings cannot be
used as anchors, which is why 19 of 20 attempt strings failed to resolve. That
is a property of the code, not of the tooling, and it is worth recording so the
next attempt does not repeat it.

---

## What would finish this

1. **Emulate.** `unicorn` 2.1.4 is installed. Map the S-Boot regions, call each
   candidate with benign arguments, and require a clean return. A wrong address
   normally faults immediately. This needs a model of eMMC/PMIC/DECON to be
   faithful, which is the bulk of the work — the reference ports did it and it
   was not quick.
2. **Separate the allocator trio.** Disassemble `0x23E07100`–`0x23E07600`
   properly. `malloc`, `malloc_large` and `free` will have distinct shapes.
3. **Anchor `boot` from the payload's own needs.** The payload must hand back to
   a known address with a restored register state. Whichever candidate accepts
   that state is the right one; that is testable in Unicorn.

Until then the honest position stands: **the layout is proven, the function
table is not, and no `param.bin` should be produced.**
