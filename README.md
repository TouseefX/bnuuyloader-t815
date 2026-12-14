# bnuuyloader-t815

Port of [CVE-2026-21155](https://github.com/meowybnuuy/bnuuyloader) (boot-logo
heap overflow → EL3) to the **Samsung SM-T815**, bootloader
`T815N0KOS2CTJ3`.

> ## Status: layout and payload base proven, 22 routines identified, exploit path
> fully traced. **Calibration is the only static item left.** Not bootable.
> Nothing to flash.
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

### The exploit path — fully traced

```
do_download        0x23E12158   prints "do_download", model "SM-T815N0"
  load_logo        0x23E07C20   strcmp switch over PARAM image names
    scr_draw_image 0x23E07B9C   loads the file, then blits
      load_file    0x23E0A4E4   name -> buffer
      image_decode 0x23E14920   *** the vulnerable routine ***
        jpeg_parse 0x23E146DC   checks 0xFF 0xD8, sets up the decoder
```

**Payload base: `0x24300000`, proven** — `jpeg_parse` stores it into the
context's output field at `0x23E14850`, and the blit indexes rows from it.

Also proven: `malloc` `0x23E07200` + core `0x23E070A8` + `free` `0x23E07224`,
`boot` `0x23E069C4` with its hand-off sequence, `printf` `0x23E05848`,
`find_part_by_name` `0x23E081EC`, and the boot-state block at `0x23E8C00C`.

See [`docs/FUNCTABLE.md`](docs/FUNCTABLE.md) for the evidence behind every line,
and [`docs/RETRACTION.md`](docs/RETRACTION.md) for the false identification this
work corrected.

## Status

[`docs/STATUS.md`](docs/STATUS.md) is the one-page truth: what is proven, what is
not, what cannot be done from here, and what would make this safe to try.

## Building and flashing

`docs/FLASH.md` is the procedure: download the image from the GitHub workflow
(**Actions -> build-param -> Run workflow -> mode: probe**), verify its hash, back up
PARAM, write it with heimdall or Odin, and how to get back.

The workflow exists so nothing is compiled locally. It needs the stock PARAM as a
release asset named `param-stock.bin`, because second PARAM image can be
distributed and the loader must be built from that tablet's own.

`t815/assemble.py --mode probe` is what it builds: the wide 2048x2049 decode with no
trap, carrying a 44-byte loader that can never execute. `--mode loader` refuses,
because the trap is unsolved and hand-back is unexecuted.

## Installing

[`docs/INSTALL.md`](docs/INSTALL.md) is the runbook. `tools/pc_preflight.sh`
checks the image hash, the stock-PARAM backup, the flash tool and download-mode
reachability before anything is written.

`t815/forge.py` assembles the image and **refuses any calibration block not
marked verified**, so a half-solved calibration cannot produce a flashable file
by accident.

## The rescue

`docs/RESCUE-T815.md` records what transfers from upstream's BOOT-side rescue and
what does not. Short version: the extent constant does not, and the rescue does not
protect against a loader that hangs. `t815/rescue.py` checks extents and refuses the
ones this dump cannot support.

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
