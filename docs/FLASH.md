# Flashing: the probe, and (later) the loader

Two different images, two different risk levels. Read the row that applies to you.

| | probe | loader |
|---|---|---|
| carries code that runs | **no** | yes |
| can hang the tablet | **no** | yes, if the trap or hand-back is wrong |
| exists today | **yes** | **no** -- `assemble.py --mode loader` refuses |
| purpose | prove the 2048x2049 decode on real silicon | start an arm64 kernel |

**Only the probe exists.** The loader is refused by the build because the trap is
unsolved (`docs/VERDICT.md`) and hand-back is unexecuted.

---

## 0. Get the image

The build runs on GitHub so nothing is compiled locally:

1. Open the repo, **Actions** -> **build-param** -> **Run workflow**
2. `mode: probe`
3. When it finishes, download the **param-probe** artifact

It contains `param.bin`, `logo.jpg` and `manifest.json`. Keep all three.

The workflow fetches the firmware from this repo's **firmware-input** release, which
holds both files extracted byte-for-byte from
`BL_T815N0KOS2CTJ3_CL13040262_QB35099354_REV02_user_low_ship.tar.md5`:

| asset | sha256 | what it is |
|---|---|---|
| `sboot.bin` | `97cd00e2a4e01e06…08d36162` | the bootloader every constant was measured against |
| `param-stock.bin` | `08ea259846dc2c97…a53d28` | the factory PARAM the image is built from |

Both hashes are asserted in the workflow, so a replaced asset fails the build instead
of quietly rebasing the numbers. `param-stock.bin` carries no IMEI, serial, MAC or
account: its only text member is `console=ram loglevel=4`.

The build is reproducible: the committed workflow and these two inputs produce
`3b8f8885…c7628` every time. If your download has a different hash, it was not built
from these inputs and should not be flashed.

---

## 1. Before anything is written

```sh
# the image you downloaded
sha256sum param.bin
# build from the firmware-input release:  3b8f88850f90b18a73ab0ace42316b3ed2219762d8a1ceac2987a2564aec7628
# must match manifest.json : sha256
```

Then the preflight, which checks the things that turn a failed attempt into a lost
tablet:

```sh
sh tools/pc_preflight.sh param.bin PARAM-stock.bin
```

It wants:

- the image hash to match `manifest.json`
- a stock PARAM backup that is really a PARAM image
- `heimdall` or Odin on PATH
- heimdall able to see the device in download mode

It prints **DO NOT WRITE** and exits non-zero if any of that fails.

### Prove download mode works before you need it

Enter download mode, confirm heimdall sees the tablet, leave, boot normally. Do this
**before** writing. A recovery path you have never exercised is not a recovery path.

---

## 2. Back up what you are about to replace

From the running 32-bit Android, over adb as root:

```sh
adb shell su -c 'dd if=/dev/block/mmcblk0p8 of=/sdcard/PARAM-stock.bin bs=1M count=8'
adb pull /sdcard/PARAM-stock.bin
sha256sum PARAM-stock.bin
```

Compare that hash with the `param-stock.bin` you gave the workflow. **If they differ,
stop** -- you are on a different build than this port was derived for.

You need root for this. If you do not have it, you do not have a backup, and without a
backup the only recovery is the firmware image you started from.

---

## 3. Write the probe

```sh
heimdall flash --PARAM param.bin
```

or with Odin: put `param.bin` in the **PARAM** slot and flash.

The partition is 8 MiB and the image is 1.19 MiB, so the write is short and the
region after it is left as it was.

---

## 4. What should happen

| what you see | meaning | what to do |
|---|---|---|
| the picture draws over the whole panel, then Android boots | **the wide decode works on this device** | nothing -- that was the test |
| the picture draws, then a hang | unexpected: the probe carries no code | download mode -> flash `PARAM-stock.bin` |
| nothing changes, Android boots normally | PARAM did not take | flash again, check the hash |
| black screen, no boot | the wrong bootloader for this offset set | **download mode -> stock PARAM** |

The probe's whole job is the first row. If the picture fills 1536x2048 of the panel
from a 2048x2049 file, the emulator's geometry model is confirmed on real hardware, and
that is the single most useful fact anyone can get from this tablet without a PC.

---

## 5. Getting back

```sh
heimdall flash --PARAM PARAM-stock.bin
```

Or the `BL_...tar.md5` you started from, as AP in Odin.

Two facts that make this less frightening than it sounds, both measured:

- **PARAM holds no PIT** (0 occurrences of `1234abcd`, 0 PIT strings, 9,728 zero bytes
  after the tar). S-Boot serves the PIT from its own code, so writing PARAM cannot
  break the recovery tool's ability to talk to the device.
- **PARAM has a format check and no signature check.** `"%s: old j4fs param"` and
  `"%s: new ustar param"` exist; no signature verification for PARAM exists anywhere
  in `sboot.bin`. That is why the exploit works, and it also means a wrong image is
  accepted rather than rejected -- so the hash check in step 1 is the only gate.

And two that are still unknown:

- the **`afw flag`**, an AFW / KNOX-deferred-enrolment value stored in PARAM, which
  cannot be read without root. It matters only if the tablet was ever enrolled.
- whether **hand-back** works. The probe does not exercise it. Nothing you can write
  today does.

---

## 6. Why the loader cannot be flashed yet

Not caution for its own sake. Two measured facts:

1. **The trap cannot be built.** A valid heap block needs `size` in `1..0x1FFFF0`,
   `free` non-zero and `next` a mapped pointer. A uniform colour `V` gives
   `size = next = V*0x01010101`; sweeping all 256 values, only `V=0x24` lands in
   S-Boot's RAM and it puts a twenty-times-too-large value in `size`. Per-byte control
   is required, and the DCT round trip removes it at low contrast.
2. **Hand-back is unexecuted.** `boot()` dies at its second statement on a NULL
   callback, and the chain of structures behind it has never been satisfied.

Flashing a loader whose trap is invalid means `malloc_core` walks an unmapped pointer:
a hang, with no code able to recover. That is why `--mode loader` refuses.
