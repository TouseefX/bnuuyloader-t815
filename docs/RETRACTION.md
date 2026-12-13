# Retraction: the "JPEG decoder" was a font renderer

An earlier revision of `docs/FUNCTABLE.md` claimed that `0x23E142A4` was the
JPEG decoder — the routine whose heap behaviour CVE-2026-21155 abuses — and that
`0x23E144D4`/`0x23E144A8` were its `decode_and_draw`/`jpeg_wrapper` wrappers.

**That was wrong.** All three claims are withdrawn. This file records the error,
the evidence that refutes it, and the lesson.

---

## What I claimed

> `0x23E142A4` — 6-argument JPEG decoder. Magic `0x4EC4EC4F` (division by 26);
> `sub r2,r3,#0x21` / `cmp r2,#0x5d` / `subls sb,r3,#0x20` bounds-checks a byte
> to 0..93; `addls sb,r2,sb,lsl #5` indexes a 26-way × 32-byte table at
> `0x23E41EB8`. Bit reader `umull`/`lsr`. **This is baseline-DCT Huffman
> decoding.**

The reasoning *looked* coherent, which is exactly why it is worth recording.

## Why it is wrong

**1. The table is a glyph atlas.** Dumping it settles the question in one step:

```
glyph 0 (byte 0x20, space):  00000000000000000000000000000000  ...all zero
glyph 1 (byte 0x21, '!'):    00011000000000000001100000000000
                             00011000000000000001100000000000
                             00011000000000000001100000000000
glyph 2 (byte 0x22, '"'):    00110110000000000000000000000000
                             00110110000000000011011000000000
```

Sparse 1-bpp patterns, in ASCII order, `'!'` then `'"'`. A Huffman table is
indexed by a *code length*, not by a printable character; it is not ordered and
is not sparse.

**2. The bounds check is printable ASCII.** `sub r2,r3,#0x21` then
`cmp r2,#0x5d` accepts `0x21`–`0x7E` — 94 characters, space through tilde. That
is a text range, not a code range.

**3. The call sites pass coordinates and a colour.**

```
0x23e05c64  bl    #0x23e0ad40                  ; r0 <- string base
0x23e05c68  ldr   ip, [pc]  ; 0x23E4A07C "RECOVERY IS NOT SEANDROID ENFORCING"
0x23e05c6c  mov   r2, #0xff0000               ; colour, blue
0x23e05c74  str   ip, [sp]                    ; string pointer on the stack
0x23e05c7c  mov   r0, #0xa                    ; x / y
0x23e05c80  bl    #0x23e144d4
```

`r2 = 0xFF0000` is RGB blue. That is drawing, not decoding.

**4. `0x23E4EC4F` is a divide-by-26 constant** used for pixel addressing inside a
glyph cell, not a DCT term.

## The real identification

| address | what it actually is |
|---|---|
| `0x23E142A4` | **bitmap-font text renderer** (94-glyph atlas at `0x23E41EB8`) |
| `0x23E144D4` | **text output** — copies a string, appends a formatted value, draws it |
| `0x23E144A8` | 6-argument forwarder to the renderer |

Credit where due: this was caught while looking for the payload base address,
by reading the call site rather than the function body. The body was ambiguous;
the caller was not.

## What this means for the port

The **real JPEG path is still unidentified.** Earlier "noise" results now make
sense: the `JFIF` strings at `0x23E53021` etc. are inside a *data blob*, not
code, and no code compares against `0xFFD8` via an immediate.

This matters directly, because the exploit's calibrated 8×8 block must be solved
against **whatever actually parses the crafted `logo.jpg`**. That routine is not
yet known, so the calibration cannot even begin.

## Lesson applied

The two identification techniques that have not failed are:

1. **read the whole function and say what it does in plain words**, and
2. **read the caller** — arguments reveal intent faster than bodies do.

Ranking by caller count was already shown to be unreliable (it assigned three
different functions to one address). Structural-pattern matching without
semantic confirmation has now failed the same way. Both are demoted.

Nothing in this repository should be trusted on pattern similarity alone. Every
entry in `t815/functable.json` carries the evidence that establishes it, and
entries are removed when the evidence does not hold.
