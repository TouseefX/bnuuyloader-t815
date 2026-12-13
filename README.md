# bnuuyloader-t815

Port of [CVE-2026-21155](https://github.com/meowybnuuy/bnuuyloader) (boot-logo
heap overflow → EL3) to the **Samsung SM-T815**, bootloader
`T815N0KOS2CTJ3`.

> ## Status: layout proven, function table 12 routines. Not bootable. Nothing to flash.
>
> This repository does **not** contain a working exploit. It contains verified
> scaffolding, a partial function table derived from structural evidence, and an
> honest gap list.
>
> - [`docs/FINDINGS.md`](docs/FINDINGS.md) — the S-Boot constants, proven
> - [`docs/FUNCTABLE.md`](docs/FUNCTABLE.md) — which functions are established
>   and which are not, and why the rest are not guessed
> - [`docs/NEXT.md`](docs/NEXT.md) — the remaining work

## Target

| | |
|---|---|
| device | SM-T815 (`gts210ltexx`), Exynos 5433 |
| bootloader | `T815N0KOS2CTJ3` |
| firmware | `BL_T815N0KOS2CTJ3_CL13040262_QB35099354_REV02_user_low_ship` |
| `sboot.bin` | 1,895,184 B, SHA-256 `97cd00e2…d36162` |
| `param.bin` | 1,157,120 B, SHA-256 `08ea2598…a53d28` |
| running kernel | `3.10.108-a11-mali15-o2-cma390`, `armv7l` (32-bit) |

This is the third Exynos 5433 S-Boot reached, after the SM-T715's
`T715XXU2CRH1` and the SM-T810's `T810XXS2DTK2`. Offsets do not transfer
between them, which is why this port exists.

## What is established

```
runtime base        0x23DE2000   (from the vector table's absolute literals)
_start              0x23E0007C   (same file offset 0x1E07C as T810/T715)
sp                  0x23ECC110   (literal at 0x23E0024C)
allocator sentinel  0x23ECD048   (unique signature match @ 0x251E0)
small sentinel      0x23ECD058
heap base           0x24F00000
mode-flag base      0x240CC848
```

### Function table

```
printf              0x23E05848   proven
boot                0x23E069C4   proven
find_part_by_name   0x23E081EC   proven
heap_init           0x23E06E68   proven
malloc_core         0x23E070A8   proven -- the allocator itself
malloc              0x23E07200   proven -- lock wrapper
free                0x23E07224   proven
get/set heap global 0x23E072A8 / 0x23E072B4   proven
clear_framebuffer   0x23E13E98   proven
jpeg_decoder        0x23E142A4   proven -- baseline-DCT Huffman decode
jpeg_wrapper        0x23E144A8   proven
decode_and_draw     0x23E144D4   proven

load_file, load_logo, put_pixel                OPEN
```

There is **no separate `malloc_large`** on the T815. See
[`docs/FUNCTABLE.md`](docs/FUNCTABLE.md) for the evidence behind every line, the
hand-off sequence in `boot`, and the overreach it caught.

## What still has to happen

See [`docs/NEXT.md`](docs/NEXT.md). In one line: the S-Boot **function table**
and the **calibrated JPEG block** are unsolved, and the first hardware boot needs
a recoverable device.

## Credits

- [meowybnuuy/bnuuyloader](https://github.com/meowybnuuy/bnuuyloader) — original
  exploit (tested on N910C only)
- [elkir0/bnuuyloader](https://github.com/elkir0/bnuuyloader) — SM-T715
  hardware-tested reference port
- [BruninTech/bnuuyloader-t810](https://github.com/BruninTech/bnuuyloader-t810)
  — SM-T810 port, whose porting plan and methodology this follows

## Licence

MIT, matching upstream. Exploit code that unlocks a bootloader is dual-use;
this is published for owners of hardware they already own.
