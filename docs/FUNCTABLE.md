# The T815 function table

**Nineteen routines established**, every one by reading the code or its callers.
Three earlier claims were wrong and are withdrawn — see
[`RETRACTION.md`](RETRACTION.md). Nothing here rests on pattern similarity alone.

Target: `sboot.bin` from `T815N0KOS2CTJ3`, SHA-256
`97cd00e2…d36162`, runtime base `0x23DE2000`.

---

## The path that matters: PARAM image → decoder

This is the chain CVE-2026-21155 abuses. Every link is now identified.

```
do_download            0x23E12158   prints "do_download", model "SM-T815N0"
  clear_framebuffer    0x23E13E98   zeroes width*height words at [geom+8]
  framebuffer fill     0x23E14254   fill rect (0,0,0x800,0x600)
  load_logo            0x23E07C20   strcmp on filename -> descriptor
    scr_draw_image     0x23E07B9C   loads the file, then blits
      load_file        0x23E0A4E4   name -> buffer, returns -1 on failure
      image_decode     0x23E14920   *** the vulnerable routine ***
        jpeg_parse     0x23E146DC   checks 0xFF 0xD8 (SOI), sets up decoder
```

### `image_decode` = `0x23E14920`

```
0x23e14934  mov   r0, #0x2c
0x23e14954  bl    #0x23e070a8      ; malloc_core(0x2C) -> decoder context
0x23e14978  bl    #0x23e146dc      ; jpeg_parse(context, buf)
0x23e1497c  cmp   r0, #1
0x23e14980  beq   #0x23e149b0      ; parsed
...
0x23e149f0  cmp   r2, #0x1f
0x23e149f4  ldrls pc, [pc, r2, lsl #2]   ; format dispatch, 1..32
```

On parse failure it falls back to `0x23E14254`, a plain framebuffer fill. On
success it reads width, height and flags from the 0x2C-byte context and jumps
through a table of 32 blit routines.

### `jpeg_parse` = `0x23E146DC`

```
0x23e14704  bl    #0x23e14648     ; read 2 bytes
0x23e14714  ldrb  r3, [sp, #8]
0x23e14718  cmp   r3, #0xff
0x23e1471c  beq   #0x23e14730
0x23e14730  ldrb  r3, [sp, #9]
0x23e14734  cmp   r3, #0xd8       ; SOI
0x23e14738  bne   #0x23e14720     ; not a JPEG -> return 0
```

It then allocates a large stack frame (`sub sp, sp, #0x280`), initialises the
decoder state via `0x23E29D90` / `0x23E2A1E0`, and installs five callbacks at
`0x23E14618`, `0x23E14640`, `0x23E146A0`, `0x23E1469C`, `0x23E14644`.

These two are the functions the calibrated 8×8 block must be solved against.

---

## The allocator, complete

| routine | address |
|---|---|
| heap init | `0x23E06E68` |
| **core allocator** | **`0x23E070A8`** |
| **`malloc`** (locked) | **`0x23E07200`** |
| **`free`** | **`0x23E07224`** |
| get / set heap global | `0x23E072A8` / `0x23E072B4` |

Core alignment `(r0+0xf)&~0xf`, first-fit with best-fit refinement, split only
above `0x1f`, returns `chunk+0x10`. `malloc` is proved to wrap it because both
touch the same byte at `0x240CD06C` (`0x240CC848 + 0x824`). **There is no
`malloc_large` on the T815.**

---

## `boot` and the hand-off

`boot` = `0x23E069C4`, prints `"\nStarting kernel at 0x%x...\n\n"`:

```
0x23e06b1c  ldr   r3, [r4]        ; kernel entry from cell [0x23E8C00C]
0x23e06b20  mov   r0, #0
0x23e06b24  ldr   r1, [r5, #0x24] ; arg1  (r5 = 0x23E8C00C)
0x23e06b28  mov   r2, r6          ; arg2
0x23e06b2c  blx   r3
0x23e06b30  b     #0x23e06b30     ; never returns
```

The boot-state block at `0x23E8C00C` is filled by `0x23E17418`, which allocates
`0x200` via `malloc`, formats `"%08X%08X%08X%08X"` into `+0x18`, and sets
`+0x98 = 0x43` (`'C'`).

---

## Everything else proven

| routine | address | evidence |
|---|---|---|
| `printf` | `0x23E05848` | 261 callers; 978/1151 sites pass a format string |
| `find_part_by_name` | `0x23E081EC` | name in r0, 132-byte records, `strcmp` at `+0x40` |
| `main` | `0x23E02994` | banner, PMU read, boot-mode dispatch |
| `text_renderer` | `0x23E142A4` | **font** renderer, 94-glyph atlas at `0x23E41EB8` |
| `decode_and_draw` | `0x23E144D4` | text output with colour `0xFF0000` |
| `clear_framebuffer` | `0x23E13E98` | zeroes `width*height` words |
| `fill_rect` | `0x23E14254` | framebuffer fill |
| `load_file` | `0x23E0A4E4` | name → buffer |
| `load_logo` | `0x23E07C20` | strcmp switch over filenames |
| `scr_draw_image` | `0x23E07B9C` | load + blit |
| `image_decode` | `0x23E14920` | 0x2C context, parse, 32-way dispatch |
| `jpeg_parse` | `0x23E146DC` | `0xFF 0xD8` check |
| `image_loader_param` | `0x23E12158` | `do_download`, model string |

Also identified: `strlen` `0x23E03D20`, `strcpy` `0x23E057F0`, `strcmp`
`0x23E03C68`, `memset` `0x23E042C8`, MD5 init `0x23E15A90`.

---

## Open

| item | state |
|---|---|
| `put_pixel` | not identified — `clear_framebuffer` and `fill_rect` are different routines |
| framebuffer stride | the blit routines index it; not yet extracted |
| **payload base address** | not established for T815 |
| **JPEG calibration** | blocked until the base address is known |

---

## Method note

Two techniques failed and are demoted:

1. **ranking by caller count** — assigned `malloc`, `malloc_large` and `free` to
   one address, which turned out to be a command dispatcher;
2. **structural pattern matching** — produced the false "JPEG decoder" that was
   actually a font renderer.

What worked, every time:

1. **follow the strings.** `"download.jpg"` led to `do_download`, then
   `load_logo`, then `scr_draw_image`, then `image_decode`, then `jpeg_parse`.
2. **read the caller, not just the callee.** Argument setup reveals intent.

Both are now the only accepted evidence.
