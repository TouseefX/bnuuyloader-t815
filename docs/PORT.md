# The port: what was built, and the one thing that is not proven

Built and pushed. Read section 5 before doing anything with `dist/`.

## 1. What is in the image

```
param.bin                     1,216,512 bytes, 29 members
  logo.jpg                    161,792 bytes, at tar offset 0x9F200
    +0x00000 .. 0x1C450        the JPEG, ends well before 0x20000
    +0x20000                   the false free block
    +0x20100                   the loader's ARM32 code, 44 bytes
    +0x24000                   stage 2 (empty in this build)
  every other member          byte-identical to the stock PARAM
```

`sha256 0fa6d32663dd86fdfd26493a7f45c454ef2278f8c3eb63395a9e80faa560060b`

The stock image is 1,157,120 bytes and the partition is 8 MiB, so the wide logo's
69 KB of extra data fits with 7.1 MB to spare. An earlier version of `assemble.py`
refused any growth at all; that was wrong and is fixed.

## 2. The loader

44 bytes of A32, assembled with keystone from source held in `t815/loader.py`, and
disassembled back to check the semantics:

```
ldr sp, =0x24168000
ldr r4, =0
ldr r5, =0x23E069C4        @ boot()
retry:
blx r5
add r4, r4, #1
cmp r4, #3
blt retry
hang:
b hang
```

Three details that came out of testing rather than writing:

- **`blx r5` with a literal, not `bl 0x23E069C4`.** `bl` with an absolute target
  assembles to a PC-relative offset from the assembly address, so at address 0 it
  became `bl 0xFFE069C4` and would have branched ~16 MB away where it actually
  loads. A literal is position-independent; confirmed at both `0` and `0x24329580`.
- **The literal pool is checked, not assumed**: `+0x20 = 0x24168000` (stack),
  `+0x24 = 0` (counter), `+0x28 = 0x23E069C4` (boot).
- **Bounded retry rather than an infinite loop.** If `boot()` returns, this stops
  after three tries instead of spinning silently through unmapped code.

## 3. What the referee says

`t815/calibrate.py` on the assembled `logo.jpg`:

```
ok 1/3: decodes cleanly, no fault
ok 2/3: 2048x2049 stride 0x1800; highest write 0x24F01800, inside the last row
ok 3/3: the 16 bytes at 0x24F00000 are exactly the forged block
        e24e43424242424242424242c0ff0f25
CALIBRATED
```

So, as far as S-Boot's own decoder can tell in the harness: the image decodes, the
overflow lands where it should, and the heap head holds exactly the block measured
from the build.

## 4. What that does and does not mean

**It means** the image is well-formed, the overflow geometry is right, and the
referee passes in both directions on a real artifact rather than a test case.

**It does not mean the loader runs, or hands back.** Check 3 compares the heap head
against a value *measured from this build*, which makes it self-consistent, not
correct. A block that matches its own picture proves nothing about whether S-Boot's
allocator does something useful with it.

## 5. The one thing that is not proven, and why

**Hand-back.** `boot()` at `0x23E069C4` cannot be exercised outside a booted S-Boot:

```
boot() called after a decode in the harness -> jumps to 0x00000000, fetch fault
```

It reads `[0x23E8C00C + 0x28]` and a flag at `+0x70` bit `0x80000` before it decides
anything, and that state comes from boot stages no emulator reproduces here. So the
loader's single important behaviour -- returning control to S-Boot when it has
nothing to start -- is the thing that cannot be tested.

That is the whole safety argument for this exploit, and it is missing. Which means:

> **`dist/param.bin` is not safe to flash.** Not "probably fine", not "works on the
> author's tablet" -- untested in the one respect that decides whether the tablet
> survives a bad attempt.

The failure mode is not a warning message. A loader that cannot hand back means
nothing in BOOT runs, no rescue runs, and the only way in is download mode with a
stock image. That is a PC and a cable, which is exactly what is not available.

## 6. What would make it safe to try

In order:

1. **A boot trace of `boot()`.** Run S-Boot from `_start` far enough to execute
   `0x23E069C4` for real, or instrument it on hardware. Until that is done, the
   hand-back path is a guess.
2. **A rescue in BOOT** (`docs/RESCUE-T815.md`). It does not save a hang, but it
   heals PARAM after S-Boot rewrites its environment.
3. **A full PARAM dump** so the rescue's extent can be identified.
4. **A PC, a cable, and download mode proven to work** before it is needed.

## 7. What is in `dist/`, and what to do with it

`dist/param.bin`, `dist/logo.jpg`, `dist/manifest.json` -- the last records
`"handback_verified": false` and the reason.

Read it, diff it against the stock image, run `tools/pc_preflight.sh`, run
`t815/calibrate.py`. Do not flash it. It is a complete, well-formed, structurally
verified artifact whose one safety-critical behaviour has never been executed.
