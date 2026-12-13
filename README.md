# bnuuyloader-t815

Port of [CVE-2026-21155](https://github.com/meowybnuuy/bnuuyloader) (boot-logo
heap overflow → EL3) to the **Samsung SM-T815**, bootloader
`T815N0KOS2CTJ3`.

> ## Status: layout proven, function table 6/11. Not bootable. Nothing to flash.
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

### Function table — 6 of 11

```
printf              0x23E05848   proven
malloc              0x23E07200   proven (lock wrapper)
malloc_core         0x23E070A8   proven (the allocator itself)
free                0x23E07224   proven
heap_init           0x23E06E68   proven
get/set heap global 0x23E072A8 / 0x23E072B4   proven

boot, load_file, find_part_by_name, load_logo,
jpeg_wrapper, decode_and_draw, put_pixel        OPEN
```

There is **no separate `malloc_large`** on the T815 — the T810's
`malloc`/`malloc_large` pair does not exist in this build; one core handles all
sizes. See [`docs/FUNCTABLE.md`](docs/FUNCTABLE.md) for the evidence and for the
overreach it caught.

The T815's data region is the SM-T715's shifted by exactly **`+0xC000`** —
confirmed independently on four values. `verify_sboot.py` enforces this; if a
different dump violates the law, it stops instead of building.

## Use

```sh
# all verification is read-only and needs nothing but python3
python3 t815/verify_sboot.py /path/to/sboot.bin
```

It re-derives the runtime base from the bytes, checks `_start`, reads the stack
literal, re-scans the allocator split, and asserts the `+0xC000` shift law. It
exits non-zero on any inconsistency.

### Tools

```sh
python3 t815/verify_sboot.py path/to/sboot.bin  # prove the constants
python3 tools/functable.py path/to/sboot.bin     # derive the function table
python3 tools/anchors.py   path/to/sboot.bin     # string-reference anchors
```

There is **no build script yet, deliberately**. A builder that emits a
`param.bin` before the function table and JPEG calibration are solved would
produce a file that bricks the device with no console to explain why.

## Safety rules this port follows

1. **Never hardcode the sentinel.** It is read from the target `sboot.bin` and
   must match the expected value, or the port aborts.
2. **Refuse ambiguity.** Exactly one valid allocator split, or stop.
3. **No borrowed addresses.** T810/T715 function addresses are cross-checks
   only, never used as call targets.
4. **Prove, don't assume.** The runtime base is recomputed from the vector
   table every run.
5. **No `--force`.** There is no flag to bypass a failed check. If you need one,
   the check found a real problem.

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
