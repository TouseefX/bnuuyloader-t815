# The T815 function table

The payload needs a set of S-Boot routines. **Twelve are now established**, all
by direct structural evidence — disassembly, call-graph shape, and call-site
argument inspection. Three remain open.

Target: `sboot.bin` from `T815N0KOS2CTJ3`, SHA-256
`97cd00e2…d36162`, runtime base `0x23DE2000`.

---

## Proven table

| routine | address | confidence | how it was identified |
|---|---|---|---|
| `printf` | `0x23E05848` | high | 261 callers; 978/1151 call sites pass a format string |
| `boot` | `0x23E069C4` | high | prints `"\nStarting kernel at 0x%x...\n\n"`, then `blx r3` and hangs |
| `find_part_by_name` | `0x23E081EC` | high | name in r0, walks 132-byte records, `strcmp` at `+0x40` |
| `heap_init` | `0x23E06E68` | medium | seeds heap, PRNG, callback table |
| **`malloc_core`** | **`0x23E070A8`** | high | 16-byte alignment, free-list, best-fit, split > 0x1f, returns `chunk+0x10` |
| **`malloc`** | **`0x23E07200`** | high | lock wrapper; writes the same byte the core reads |
| **`free`** | **`0x23E07224`** | high | header at `r0-8`, coalesces both directions |
| get/set heap global | `0x23E072A8` / `0x23E072B4` | high | `return 0x240CD070` / write it |
| `clear_framebuffer` | `0x23E13E98` | high | zeroes `width*height` words through `[geom+8]` |
| **`jpeg_decoder`** | **`0x23E142A4`** | high | baseline-DCT Huffman decode — see below |
| `decode_and_draw` | `0x23E144D4` | high | builds descriptor, calls the 6-arg forwarder |
| `jpeg_wrapper` | `0x23E144A8` | medium | 6-arg forwarder to the decoder |

Also identified but not needed by the payload: MD5 init at `0x23E15A90`
(IV `0x67452301`/`0xEFCDAB89`/`0x98BADCFE`), memset at `0x23E042C8`,
`strcpy` at `0x23E057F0`, `strlen` at `0x23E03D20`, `strcmp` at `0x23E03C68`.

---

## The allocator, completely mapped

| routine | address |
|---|---|
| heap init | `0x23E06E68` |
| **core allocator** | **`0x23E070A8`** |
| **`malloc`** (locked) | **`0x23E07200`** |
| **`free`** | **`0x23E07224`** |
| get heap global | `0x23E072A8` |
| set heap global | `0x23E072B4` |

**Core (`0x23E070A8`)** — three independent tells:

```
0x23e0711c  add   ip, r0, #0xf
0x23e07124  bic   ip, ip, #0xf        ; align to 16 bytes
0x23e0719c  cmp   r2, #0x1f           ; split only if remainder > 0x1f
0x23e071b8  str   ip, [r0, r2]!       ; carve
0x23e071ac  add   r0, r0, #0x10       ; return chunk + 16-byte header
```

Free-list walk is first-fit with best-fit refinement:

```
0x23e0715c  cmp   ip, r2              ; big enough?
0x23e07160  bhi   #0x23e0717c         ; no -> next
0x23e07168  moveq r0, r3              ; first fit
0x23e07174  cmp   r2, r4
0x23e07178  movlo r0, r3              ; a smaller one is better
```

**`malloc` is proved to be the wrapper for that core** because both touch the
same lock byte:

```
0x23e07204  movw  r4, #0xc848 ; movt r4, #0x240c    ; r4 = 0x240CC848
0x23e07210  strb  r3, [r4, #0x824]                  ; set   lock 0x240CD06C
0x23e07214  bl    #0x23e070a8                       ; -> core
0x23e0721c  strb  r3, [r4, #0x824]                  ; clear lock

0x23e07118  ldr   r2, [pc, #0xd8]                   ; literal 0x240CC848
0x23e0712c  ldrb  r1, [r2, #0x824]                  ; read same lock
```

`0x240CC848 + 0x824 = 0x240CD06C`. One byte, two functions, one allocator.

> **There is no `malloc_large` on the T815.** The T810's `malloc`/`malloc_large`
> pair does not exist in this build; one core handles every size.

---

## The JPEG decoder

This is the routine whose heap behaviour the CVE abuses, so it got the closest
reading. `0x23E142A4`, six arguments:

```
0x23e142d8  movw  ip, #0xec4f
0x23e142dc  movt  ip, #0x4ec4        ; magic 0x4EC4EC4F = division by 26
...
0x23e142f8  ldrb  r3, [r1, ip]       ; next input byte
0x23e14300  sub   r2, r3, #0x21
0x23e1430c  cmp   r2, #0x5d          ; bounds: byte-0x21 <= 93
0x23e14310  subls sb, r3, #0x20      ; index = byte - 0x20
0x23e14324  addls sb, r2, sb, lsl #5 ; 26 entries x 32 bytes at 0x23E41EB8
0x23e14314  umull ip, r3, r1, ip     ; bit-buffer multiply
0x23e14330  lsr   r3, r3, #4
```

A 26-way table of 32-byte entries, indexed by a bounds-checked byte, feeding a
multiply-shift bit reader: that is a baseline-DCT Huffman decode table. There is
no ambiguity about what this function is.

Call chain for the logo path:

```
decode_and_draw 0x23E144D4  (descriptor + formatted string)
   -> jpeg_wrapper 0x23E144A8  (6-arg forwarder, "mov ip,#2; str ip,[sp,#8]")
      -> jpeg_decoder 0x23E142A4
```

The exploit's calibrated 8x8 block has to be solved against `0x23E142A4`'s own
allocation sequence. That work is still open.

---

## `boot` and the hand-off

`boot` = `0x23E069C4`. The hand-off is on the page:

```
0x23e06b1c  ldr   r3, [r4]           ; r3 = kernel entry, from cell [0x23E8C00C]
0x23e06b20  mov   r0, #0
0x23e06b24  ldr   r1, [r5, #0x24]    ; arg1  (r5 = 0x23E8C00C)
0x23e06b28  mov   r2, r6             ; arg2
0x23e06b2c  blx   r3                 ; jump to the kernel
0x23e06b30  b     #0x23e06b30        ; never returns
```

The boot-state block at `0x23E8C00C` (all `.bss`, so zero on disk) has a
pointer to the boot-args structure at `0x23E77164`, a `is_linux` byte at `+0x98`
(set to `0x43` = `'C'` by the boot-mode logic), and two further bytes at
`+0x99`/`+0x9A`. Nine references to this block sit in `0x23E17418`, which is
what fills it.

---

## Open — not guessed

| routine | state |
|---|---|
| `load_file` | **open** — not separated from the eMMC readers |
| `load_logo` | **open** — `"logo.jpg"` is only referenced from the LPM/charger splash path, not the boot logo path |
| `put_pixel` | **open** — `clear_framebuffer` was found instead, which is not the same thing |

**Why they stay empty.** A wrong `bl` target does not raise an error, it hangs —
and a hang before the hand-back is the unrecoverable case on a device with no
console and no download mode. The allocator and the decoders were worth solving
properly because the payload must call them; a guessed address there would
guarantee failure.

---

## A wrong answer, caught

`0x23E072CC` sits in the allocator region, is called from 13 sites, and an
earlier ranking assigned `malloc`, `malloc_large` **and** `free` to it. All
three were wrong. It is a command dispatcher:

```
0x23e072e0  bl    #0x23e04340        ; read a 0x400-byte record
0x23e072f4  bl    #0x23e05848        ; printf it
0x23e072fc  cmp   r5, #0x64          ; 'd'
0x23e07304  cmp   r5, #0x65          ; 'e'
0x23e0730c  cmp   r5, #0x66          ; 'f'
```

Three functions collapsing onto one address was the visible symptom. Reading the
code is what caught it — and is why nothing above is filled in on ranking alone.

---

## Also established

The `androidboot.*` property strings at `0x23E4A50C`–`0x23E4A648` are a
**contiguous pointer table**, indexed at runtime, not a literal pool. That is why
19 of 20 string anchors failed. A property of the code, not the tooling.

---

## Status

```
proven        12 routines, including the whole allocator and the JPEG decoder
open           3 routines (load_file, load_logo, put_pixel)
layout         proven (docs/FINDINGS.md)
JPEG calibration   open
hardware validation   requires a PC
```
