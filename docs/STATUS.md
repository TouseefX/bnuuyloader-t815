# Where this port stands

One page, no spin. Last updated at commit `4c1eee8`.

## Finished, and proven

| thing | how it is proven | artifact |
|---|---|---|
| Image identity and layout | 6-gate read-only verifier passes on the real `sboot.bin` | `t815/verify_sboot.py` |
| Runtime base `0x23DE2000`, vector table, `+0xC000` law | read + cross-checked | `FUNCTABLE.md` |
| Allocator map and sentinels | disassembled, literals resolved | `FUNCTABLE.md` |
| **Payload base `0x24300000`** | one literal in the image; `ldr`→`str`→blit trace | `FUNCTABLE.md` |
| **Decoder context layout** | written by the real decoder and read back | `TRACES.md` |
| Exploit call chain | each call site read, arguments followed | `FUNCTABLE.md` |
| 22 routines | semantic confirmation, not pattern matching | `functable.json` |
| Huffman decoder `0x23E2DE08` | instrumented call site, table struct mapped | `TRACES.md` |
| Allocation traces for 6 images | Unicorn, real code, measured | `docs/traces/*.json` |
| The image assembler | refuses any unverified calibration block | `t815/forge.py` |
| The install runbook + PC preflight | exits `DO NOT WRITE` on any failure | `INSTALL.md`, `tools/pc_preflight.sh` |
| Extent checking for a rescue | refuses extents the dump cannot support | `t815/rescue.py` |
| **S-Boot's allocator** | the real code runs under Unicorn, no model needed | `tools/full_decode.py` |
| The allocator's two arenas | decoded from the flag at `0x240CD06C` | `TRACES.md` |

Everything above is in the repo, pushed, and reproducible from the commands in the
docs. `safety_check.py` passes 9/9.

## Not finished, and not close

**The emulator now runs the full decoder.** `image_decode 0x23E14920` returns with
zero faults on all four stock images, writes all 3,145,728 pixels, and its output
matches Pillow's independent decode (0 of 11,011 sampled pixels differ by more than
8). It is an oracle, not a probe. Three earlier diagnoses in `TRACES.md` were
retracted -- all three came from the harness, not the binary.

**The 8×8 calibration.** This is the one thing between "the analysis is correct" and
"there is a flashable image". What is known:

- The block's job is on the bytes the decoder writes, not the buffers it asks for
  (384 positions swept; the allocation sequence never moved).
- A claimed height one row past the real one **does** break it: 2048 returns, while
  2049 / 2060 / 2100 all fault inside `free` (`0x23E07230`), walking off the end of
  its own structures. That is a real finding and is **not** yet the exploit: the
  emulator aborts on an unmapped access where hardware would read it.
- The allocator is no longer modelled at all: `tools/full_decode.py` executes the
  real `malloc_core` and `free`, which need no callbacks. Stock PARAM bytes decode
  to a perfect match against Pillow (0 of 64,460 samples differ by more than 8).
- It has **two** arenas, chosen by a flag at `0x240CD06C` that boot code sets:
  `0x24F00000` (large) or `0x240CC848` (small). Which one the logo decoder draws
  from is decided before the logo is drawn, and the emulator guesses it with `--sp`.
- So the remaining unknown is not the allocator but **the flag's real value at logo
  time**, which only a boot trace or hardware can settle.
- A one-row height lie does not overflow: with the real allocator the 2049 image
  stops on a NULL call before its last row is blitted.

To finish it needs the engine's internal structures modelled — mapping how the
component struct, the arithmetic decoder state and the per-length offset tables fit
together, then filling them from the JPEG's own DHT segment and running to the
progressive scan. That is reverse-engineering, not a missing constant, and it does
not have a known end date.

## Not possible from here, by anyone

| blocker | why |
|---|---|
| Taking a full PARAM dump | needs root on the tablet; the firmware image is 1.1 MiB of an 8 MiB partition |
| Settling the rescue extent | needs two dumps across a reboot |
| Building a rescue boot image | needs a 32-bit kernel + initramfs build |
| Writing anything to the tablet | no PC, no cable, no download mode |

## What would make this safe to try

In order, and none of them can be skipped:

1. **The calibration solved and checked against the real decoder.** Until then the
   loader is a guess, and a wrong loader hangs.
2. **A rescue in BOOT.** It does not save a hang (see `RESCUE-T815.md`), but it heals
   PARAM after S-Boot rewrites its environment, which otherwise looks identical to a
   loader that never works.
3. **A full PARAM dump and a known extent**, so the rescue can identify a good loader.
4. **A PC, a cable, and download mode tested before it is needed.**

## Read this before anything else

[`docs/VERDICT.md`](docs/VERDICT.md) answers four questions from runs: is the harness
faithful, would hand-back work, would the rescue work, and is the probe a good idea.

Its conclusion, and the reason it outweighs everything else in this file: **HEIMDALL
reads a PIT from PARAM before it can flash anything.** A rebuilt PARAM that the tool
cannot read a PIT from removes the ability to write the stock PARAM back. The worst
case is therefore not "the loader hangs" but "the loader hangs and the tool that would
fix it needs the partition the loader broke."

## The honest position

The analysis is done and it holds up — the base, the layout, the call chain, the 22
routines, the context struct, the Huffman decoder. That is real work and it is
proven, not asserted.

The calibration is not done. It is the hard part, it is the safety-critical part, and
guessing at it is exactly what would cost a tablet. Nothing in this repository will
emit an image that has not passed `verify_logo.py`, and `forge.py` refuses a block
that is not marked verified, so the repository cannot produce a dangerous file by
accident.

**This is not a loader ready to flash. It is a port that knows exactly what it does
not know.**
