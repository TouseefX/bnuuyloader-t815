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

Everything above is in the repo, pushed, and reproducible from the commands in the
docs. `safety_check.py` passes 9/9.

## Not finished, and not close

**The emulator now runs the decoder.** With a correct bump allocator the parse
returns on all four stock images with zero faults, and stock writes stay ~6 MiB
inside the buffer. Two earlier diagnoses in `TRACES.md` were retracted: both came
from the harness, not the binary.

**The 8×8 calibration.** This is the one thing between "the analysis is correct" and
"there is a flashable image". What is known:

- The block's job is on the bytes the decoder writes, not the buffers it asks for
  (384 positions swept; the allocation sequence never moved).
- Inflating the claimed height does **not** overflow: 2048, 2049 and 2100 rows all
  produce byte-identical writes. The decoder respects the data it has.
- So the overflow must come from the entropy content, and this harness does not yet
  report which symbols produce which bytes.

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
