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

## The risk that outweighs everything else

**HEIMDALL reads a PIT from the device before it can flash anything.** On Samsung
devices that PIT comes out of PARAM. Our rebuilt image replaces PARAM's first
1,216,512 bytes with a tar the device never had.

If HEIMDALL cannot read a PIT from it, then **HEIMDALL can no longer write to the
device at all** — including writing the stock PARAM back. And an Odin app on an
Android TV box, reaching the tablet over USB in download mode, is exposed to the same
problem.

So the worst case is not "the loader hangs". It is:

> the loader hangs **and** the recovery tool that would fix it needs the partition the
> loader broke.

That is a chain I cannot break from here. Any of these would:
- a recovery path that does not depend on PARAM (a host tool speaking the download
  protocol directly, not via a PIT)
- a proven way to restore download mode
- the stock PARAM already written to somewhere the tablet can read without a host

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
