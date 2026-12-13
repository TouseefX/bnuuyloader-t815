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

## What I would do, in order

1. **Do not flash the loader.** Its hand-back is unexecuted and the recovery depends
   on the partition being modified.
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
