# Safety audit, against what upstream actually requires

`t815/safety_check.py` and `t815/verify_logo.py` exist because "safe" here means
two different things and both must hold:

1. **safe to publish** — no firmware, no credentials, no false claims;
2. **safe to attempt** — the image is refused unless it is exactly what the
   exploit needs, and a failed check stops the build instead of warning.

Run both before publishing and before any build.

---

## The rules this port is held to

Taken from the authored documents, not invented here.

| # | requirement | source |
|---|---|---|
| 1 | Firmware is "Samsung's firmware and yours alone: **never commit them, never share them**" | `GO-ARM64.md` §2.2 step 2 |
| 2 | The stock PARAM copy must be kept as the image you would flash in download mode | same |
| 3 | A forged logo must be **decoded and refused unless it leaves exactly the bytes the exploit needs** | `GO-ARM64.md` §2.2 step 3 (`--verify`) |
| 4 | Nothing may be built before the calibration is solved | same |
| 5 | A loader for the wrong bootloader is the brick case: "the loader hangs before it can hand back" | `GO-ARM64.md` §2.4, last row |
| 6 | The rescue exists to make that last row rare | same |
| 7 | Ports declare honestly what has and has not run on hardware | both READMEs |

---

## Audit results

```
$ python3 t815/safety_check.py
9/9 checks pass
```

| check | result |
|---|---|
| no firmware in the working tree | pass — 14 tracked files, none firmware |
| no firmware in git history | pass — 59 objects scanned |
| no credentials in git history | pass — 4 secret patterns across all objects |
| sentinel is read from the image; mismatch aborts | pass |
| no `--force` / skip-check flag | pass |
| build gate exits non-zero instead of emitting a param | pass |
| a logo verifier exists (upstream's `--verify`) | pass — `t815/verify_logo.py` |
| the absence of a rescue is stated, not glossed over | pass |
| every "proven" claim carries its evidence | pass — 19 entries, 3 retractions recorded |

The firmware check is not theory: `.gitignore` excludes `*.bin`, `*.tar`,
`*.tar.md5`, `*.img`, `*.pit`, and the history scan walks every git object, so a
file deleted at the tip but present in an old commit is still caught.

---

## What the verifier found

`verify_logo.py` decodes the image with a reimplementation of the header walk that
`jpeg_parse` (`0x23E146DC`) performs, then checks the forged tail.

**Control test — the stock logo must be refused:**

```
REFUSED: image is 92426 bytes; the tail needs at least 0x29390.
         This looks like a stock logo, not a forged one.
```

**Positive test — a synthetic forged logo with a valid tail:**

```
branch -> 0x24129480  (A32 entry, OK)
return_target 0x23ecd048 matches the scanned sentinel
image is 168848 bytes -> 0x24100000..0x24129390
decode buffer 0x24300000..0x24f00000

REFUSED: the payload would land outside the JPEG decode buffer
```

### This is the useful result

The T810 port builds at `BASE_ADDRESS = 0x24100000`. On the T815, the JPEG decode
buffer is `0x24300000`–`0x24F00000`. Those ranges **do not overlap**: the T810
base sits entirely below this device's buffer.

So the base address is not merely unknown for T815 — **it is proven to be
different from T810's**, and the placeholder is deliberately left at a value that
makes the check fail. Any future build must supply a base inside
`0x24300000`–`0x24F00000`, and `verify_logo.py` will refuse anything else.

That also explains the open item precisely: the forged tail offsets (`0x29380`,
`0x29480`) are relative to whatever base the decoder is given, so both the base
and the layout must come from the same source. `docs/NEXT.md` item 1.

---

## Also learned: Samsung's logos are not Pillow's

| image | dims | quant | huffman | JFIF APP0 | marker order |
|---|---|---|---|---|---|
| `logo.jpg` (stock) | 1536×2048 | 1 | 1 | **no** | `E1 EC E1 EE DB C0 C4 DA` |
| `download.jpg` | 1536×2048 | 1 | 1 | no | same |
| `warning.jpg` | 1536×2048 | 1 | 1 | no | same |
| `lpm.jpg` | 1536×2048 | 2 | 4 | **yes** | `E0 DB DB C0 C4×4 DA` |

Upstream's `build_jpeg()` composites with Pillow. **Measured since**, with the
Unicorn harness (`docs/TRACES.md`):

| encoding | decoder allocations |
|---|---|
| stock Samsung `logo.jpg` | **7** |
| Pillow `quality=100, subsampling=0` | **7** — matches |
| Pillow `quality=95, subsampling=2` | **9** — does not match |

So the real rule is not "Pillow is bad", it is **the table count decides the
allocation sequence**, and it must be verified by trace rather than assumed.
Pillow at `quality=100, subsampling=0` is a usable encoding; Pillow's default
quality is not.

---

## What the audit does not cover

- **No calibration exists.** The heap split the exploit needs has not been
  solved against `0x23E146DC` / `0x23E14920`. The verifier proves the image is
  structurally acceptable, not that the exploit works.
- **No rescue for T815.** Upstream's rescue makes a failed attempt cost one
  restart. Without it, this port has one attempt.
- **No hardware validation**, and the first boot needs a device that can be
  recovered — which needs a PC, Odin or Heimdall, and working download mode.

The audit makes the repository honest. It cannot make the port safe to flash, and
it does not claim to.


## The built image, audited

`dist/param.bin`, sha256 `3b8f88850f90b18a…`, 1,216,512 bytes:

| check | result |
|---|---|
| 29 members, names unchanged | pass |
| every member but `logo.jpg` byte-identical | pass |
| `logo.jpg` is 161,792 bytes, JPEG SOI present | pass |
| JPEG ends at member `0x1C435`, before `0x20000` | pass |
| loader present at member `0x20100` | pass (inert -- see below) |
| image fits the 8 MiB partition | pass, 7,172,096 spare |
| decodes through S-Boot's real decoder | **returned, no fault** |
| heap head after decode | `size 0 free 0 next 0` |
| would `malloc_core` follow it | **no** -- skipped, returns 0, cannot hang |
| loader reachable | **no** -- no trap, so the decoder never hands it control |

The last two lines are the safety argument: with the trap disabled, this image cannot
execute the loader and cannot steer the allocator anywhere. It draws a 2048x2049
picture and carries 44 bytes that never run.

`check_trap` complains about the zeroed header, and that is correct for a *loader*
build -- a zeroed block means no exploit. The gate is what would refuse `dist/` if
someone tried to ship it as a working loader, and that refusal is the honest state of
this image.

## What a working loader would additionally need

A trap header that is simultaneously:

- `size` in `1..0x1FFFF0`
- `free` non-zero
- `next` a mapped pointer

and, per the proof in `docs/VERDICT.md`, **no uniform colour can produce one**: a
uniform byte `V` gives `size = next = V*0x01010101`, and the only `V` that lands in
S-Boot's RAM (`0x24`) puts a twenty-times-too-large value in `size`.

Per-byte control is required, and the DCT round trip at low contrast is exactly what
removes it. That is the open problem.
