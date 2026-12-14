# Verdict: is it safe to flash, and what are the real risks

Everything below is from a run, not an opinion. Four questions, in the order they
matter.

---

## 1. Is the harness faithful enough to trust its verdicts?

**Partly, and the part that matters is good.**

The one thing the harness guesses is which of the two arenas the decoder uses
(the `SP_MALLOC` flag at `0x240CD06C`). Tested directly:

```
flag=0 (small arena)  returned  1536x2048 stride 0x1200  pixels sha ebc23fc979f8ce3f
flag=1 (large arena)  returned  1536x2048 stride 0x1200  pixels sha ebc23fc979f8ce3f
```

**Identical pixels and identical geometry either way.** So the arena guess does not
affect the decode or the exploit result — the decoder passes its destination
explicitly (`0x24300000` from `jpeg_parse`'s own literal), and the arena only moves
its private buffers.

That is the strongest faithfulness result in this port: the exported answer does not
depend on the one thing the harness guesses.

What is *not* faithful: the harness never runs boot stages, so every global and driver
structure S-Boot builds before the logo is empty. That is what stops `boot()`.

## 2. Would hand-back work?

**Unknown, but not blocked by hardware — blocked by a finite chain of globals.**

Traced statement by statement:

```
boot() 0x23E069C4
  0x23E069D4  bl 0x23E0ADE4          -> fine
  0x23E069E0  bl printf 0x23E05848   -> dies: printf calls through a NULL at [0x23E8C00C+0x88]
```

With `printf` stubbed, `boot()` runs the whole key-check path and reaches
`0x23E06B38`. That function reads `[0x240D29BC + 0x48]` and then `[that + 0x34]` —
a global driver handle that is NULL in the harness.

With `printf` stubbed **and** that global given a non-null object, `boot()` continues
past it to `0x23E06A20` before stopping on an undefined instruction.

**So hand-back failure is a chain of uninitialised structures, not an absence of
hardware.** Each one is a real dependency that boot code fills in. In principle the
chain could be enumerated and satisfied; in practice each satisfied link reveals the
next, and the ones that touch the eMMC, PMIC and display controllers need the actual
device.

**Conclusion: hand-back is plausible and unproven. It is not "impossible", and it is
not "verified".** Saying either would be a lie.

## 3. Would the rescue work, and would flashing work?

The rescue has three hard problems, all independent:

| problem | status |
|---|---|
| it needs a full PARAM dump to know the extent | needs **root**; the firmware image is 1.1 MiB of an 8 MiB partition, and `0x700000` does not exist in it |
| it lives in BOOT, and BOOT is only reached when something hands back | **cannot fix a hang** |
| building it needs a 32-bit kernel + initramfs | needs a **PC** |

Flashing works in principle — PARAM is one of the few partitions writable without a
signature, which is the whole reason the exploit exists, and this device already has
`androidboot.warranty_bit=1` and `odin_download=1`.

## 4. Is the probe a good idea?

**Yes, with one caveat that changes its value.**

The probe is the same 2048x2049 geometry with **no trapped block and no code**, so it
must stop at exactly 2048 rows and leave the heap untouched. Nothing in it can hang.

But it still writes PARAM, and PARAM is exactly what a recovery tool may need.

---

## The PIT alarm, retracted

An earlier version of this document said HEIMDALL reads its PIT out of PARAM, so
overwriting PARAM could remove the ability to write the stock PARAM back. **That was
wrong, and it is measured wrong, not argued away:**

```
PARAM, 1,157,120 bytes:
  PIT magic 1234abcd:        0 occurrences
  'PIT' / 'pit' / 'SUM' / 'GPT' strings:  0
  the 9,728 bytes after the tar:          0 nonzero bytes
```

PARAM holds a tar of pictures and nothing else. S-Boot serves the PIT itself --
`process_rqt_pit`, `pit_check_integrity`, `pit_check_signature`, `pit_write` are all
in `sboot.bin` -- and the partition table it serves comes from its own code and
storage, not from the bytes this port rewrites.

So overwriting the first 1.2 MB of PARAM cannot break PIT serving. The dominant risk
I raised does not exist, and `docs/STATUS.md` has been corrected.

## The risk that does exist: the built trap is invalid

Measured on the artifact in `dist/`:

```
stock 1536x2048            0x24F00000: size 0x1FFFB0 free 1 next 0x23ECD048  VALID
assembled 2048x2049 + trap 0x24F00000: size 0x42434EE2 free 0x42424242
                                        next 0x42424242                  INVALID
```

The trap writes garbage over the arena's first block. `malloc_core` would follow
`next = 0x42424242` into unmapped memory and hang -- which is exactly the failure this
port has spent its whole life trying to avoid.

The cause is measurable, not mysterious: a uniform colour gives a uniform byte value,
so `size`, `free` and `next` all become the same repeated byte. A valid header needs
`size <= 0x1FFFF0` and `next` to be a pointer, and no single repeated byte satisfies
both.

**So `dist/param.bin` is not merely unverified. It is currently wrong**, and would be
more dangerous than a stock PARAM. `assemble.py` should refuse it; it does not yet
check that the trap block it produces is a usable block header, and that check is the
next thing to add.

## Why the trap cannot be fixed by choosing a better colour

A valid block header needs three things at once:

| field | requirement |
|---|---|
| `size` | `1 .. 0x1FFFF0` |
| `free` | non-zero |
| `next` | a mapped pointer, `0x23E00000 .. 0x25100000` |

A uniform colour gives every byte the same value `V`, so `size = next = V*0x01010101`.
Swept all 256 values:

```
V=0x24 -> next 0x24242424   (inside RAM, good)   size 0x24242424  (> 0x1FFFF0, fatal)
every other V -> next outside RAM
uniform values that give a valid header: NONE
```

**Only `V=0x24` even reaches S-Boot's RAM, and it puts 0x24242424 into `size`, which is
twenty times the arena.** So the uniform-block technique -- which is exact and which
every measurement in `TRACES.md` uses -- **cannot produce an exploitable header. No
choice of colour fixes it.**

The trap therefore needs per-byte control, and that is the thing measurements showed
does not survive the DCT round trip at low contrast: a per-pixel pattern against a
uniform floor is small AC coefficients, and quantisation removes them.

**This is the honest end of the current approach.** Not "more work needed on the
trap", but "the technique that gives exact control also makes the required values
unreachable".

## 5433 security: what a PARAM write actually touches

Checked against `sboot.bin` rather than reasoned about:

| check | verdict |
|---|---|
| does S-Boot verify PARAM's **format**? | **yes** -- `"%s: old j4fs param"` and `"%s: new ustar param"`, so the tar must parse as ustar. `assemble.py` keeps every member and the ustar headers, so this passes. |
| does S-Boot verify PARAM's **signature**? | **no signature check exists for PARAM anywhere in the image.** `pit_check_signature` exists for PIT, `pit_check_system_signature` for images flashed by download; PARAM is read with `read_param_file` and drawn. That absence is why the exploit exists. |
| TIMA / SEAndroid / dm-verity | they verify the **kernel and ramdisk** you boot. PARAM is not in their scope, and nothing here changes BOOT, RECOVERY or SYSTEM. |
| KAP / KNOX / fuses | **already blown on this device**: `[EFUSE] warranty bit is already set.`, `androidboot.warranty_bit=1`. A fuse cannot be blown twice. |
| **[CC MODE]** | a **carrier** check: `[CC MODE] Failed. Invalid Magic` and `DOWNLOAD IS BLOCKED BY CC MODE`. Only active on carrier-locked firmware. |
| **`afw flag`** | the one to watch. `afw flag : %02X %02X %02X %02X` -- an **AFW (Android For Work) / KNOX-deferred-enrolment** flag. It lives in PARAM. If it is non-zero, rewriting PARAM could disturb a managed-device configuration. **This device's value is unknown and cannot be read without root.** |

So: no new security fuse, no signature check on PARAM, and TIMA does not look at it.
The one genuinely unknown item is the `afw flag`, and it matters only if this tablet
was ever enrolled in a managed scheme, which a personal tablet normally is not.

## What I would do, in order

0. **Do not flash. The image is invalid, and the reason is now a proof rather than a
   bug report** -- see the section above. `assemble.py` has a `check_trap` gate that
   refuses this class of header, added after the fact because it should have existed.
2. **Establish the recovery first.** Before any PARAM write: confirm HEIMDALL can
   read a PIT from the *modified* image, or find a host tool that does not need one.
   This is testable without touching the tablet, by pointing HEIMDALL at
   `dist/param.bin` and seeing whether the PIT is found.
3. **Only then the probe.** It carries no code, so it cannot hang; its purpose is to
   confirm the wide decode on real hardware.
4. **Only then the loader**, and only after hand-back is either proven in a fuller
   harness or accepted as a risk with recovery demonstrably independent of PARAM.

## The one-line answer

**Not safe to flash.** Not because the image is malformed — it is structurally
verified and passes every check I can run — but because its one safety-critical
behaviour is unexecuted, and the recovery path probably depends on the partition the
write modifies.

## Follow-up: per-byte control, attempted

The uniform-colour proof above stands, so the remaining route is per-byte control: put
the four header bytes in the first four pixels of row 2048 and let the DCT round trip
carry them. Tried, and the result is not zero but **one**.

Method: build the card at quality 100, subsampling 0, decode it, read the last row.
The naive placement (pixel RGB = the four target bytes) came out off by one on four
bytes. A damped least-squares solve over the 24 pixel channels did not close it, and
neither did integer hill-climbing or widening the solve to the whole 8-row block. The
reason is visible in a single experiment: changing one channel of one pixel also moves
a neighbouring byte (red in pixel 1 moved the blue of pixel 0), because the RGB<->YCbCr
round trip mixes the channels. So each of the 12 bytes is a small function of many
pixels, and at the block edge the solution wants a negative value that saturates at 0.

The measured shortfall, aiming at a deliberately enlarged whole-block header:

```
aimed  size=0x001FFFB0  free=1  next=0x23ECD048
got    size=0x011FFFB1  free=1  next=0x23EDD048
```

One byte landing high turns `size` from 2,097,072 (inside the 0x1FFFF0 limit) into
18,874,289 -- nine times the arena. `next` did land in RAM. So the technique reaches
*close*, not *exact*, and a header that is off by one byte is not a header.

This is a measurement about DCT rounding, not about intent: it says a per-pixel
placement on the last row is not sufficient, not that no block of pixels can be made
to work. A search over the full 64-pixel block with a validity objective (rather than
an exactness objective) is the next thing to try, and is cheap to run.

## Correction, and the true instrument

The per-byte attempt above used **Pillow** as its decoder. S-Boot's decoder does not
agree with Pillow on the last row: the same JPEG gave Pillow `b1ff1f0101010000...` and
S-Boot `6a0c190308020405...`. So every Pillow-derived conclusion about the header was
measuring the wrong thing.

The real decoder costs **5.3 s** a run once the per-write Python hook is not reading the
PC every time (the 130 s figure was that hook). Measured against it:

- only block rows **2041..2048** reach the header; 2033..2040 and 2040..2047 leave it
  zero, confirming the geometry on the real decoder and not just in Pillow;
- a uniform colour 66 gives `e24e4342 42424242 42424242 c0ff0f25` -- the same bytes the
  earlier uniform measurements reported, so those stand;
- byte 3, the high byte of `size`, is **0 for free** when the pixel is near black (aim
  0..2 gives 0, aim 4 gives 3, aim 32 gives 30). So the "software floor" is not a wall:
  it is not that `size` cannot be small, it is that the per-channel response is roughly
  diagonal and the last row cannot be set independently of its neighbours.

Three attempts to close the last few bytes against the real decoder: a Newton solve
without damping (err 232 -> 532, diverged), one with damping and clipped steps
(err 785 -> 627, not converging in 5 iterations), and a direct search (no valid header).
Each step costs 12 decodes, about 70 s.

So: the honest state is that the trap needs a solver that searches the **whole 8x8
block** against the real decoder, one byte at a time with a local model, not a
row-only linear solve. That is tractable (5 s a decode, and the response is close to
diagonal) but it is not done here. The loader still cannot fire, and stage 2 is still
empty.

## Replacing the artificial zero-only search restriction

The `malloc_core` predicate is **not** a cap invented by the image-building script:
S-Boot skips a block only when `size` is outside `1..0x1ffff0` or `free == 0`.
Changing our Python cannot remove that behavior; changing the bootloader would be a
separate binary patch and is not a safe porting step.

I did remove the search tool's artificial inability to explore non-zero candidates.
`tools/trap_search.py` now emits only offline JPEG/NPY/JSON research outputs, encodes
the full 2048x2049 canvas, and uses S-Boot's own decoder as the oracle. Its validity
score retains the allocator's actual size/free/next-pointer conditions. The older
`block_forge.py` still refuses a non-zero image by default, but `--lab-only` allows
an explicit experimental JPEG; it cannot create a PARAM or a tar. These are not
flash candidates.

Instrument check: a uniform RGB 66 block passed through the new oracle in 5.29 s and
returned the previously measured real-S-Boot header exactly:
`e24e43424242424242424242c0ff0f25`. A black starting block returns a zeroed head and
is invalid. The search code is therefore using the intended decoder, but **no valid
header or safe trap has been found**. Emulator predicate matches would still not
establish device boot safety or hand-back.
