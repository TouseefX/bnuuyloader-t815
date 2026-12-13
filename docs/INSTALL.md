# Installing on the tablet

Read this before anything else: **the images in `dist/` are not certified for
your device.** As of this writing `dist/` contains nothing, because the 8×8
calibration is unsolved (`docs/TRACES.md`). This file exists so that when it *is*
solved, applying it is a sequence of commands, not a research project.

---

## What you need

| item | why | have it? |
|---|---|---|
| a PC running Linux | the tablet cannot write its own PARAM | no |
| a USB cable | the only path to the device | no |
| `heimdall` or Odin | the only PARAM writers | no |
| working download mode | the recovery path if a write fails | no |
| the stock PARAM | the way back | **yes** — from `BL_T815N0KOS2CTJ3...tar.md5` |

None of the first four can be worked around. There is no on-device path to
replacing PARAM, and without download mode a bad write is unrecoverable.

---

## Order of operations

### 0. Before you touch anything

```sh
# on the PC
sha256sum param.bin          # must match manifest.json:param_sha256
python3 t815/verify_logo.py --param param.bin --sboot sboot.bin
# expects: ACCEPTED  (exit 2 means accepted-but-uncalibrated)
```

Verify before every write, not once. `verify_logo.py` re-derives the sentinel
from `sboot.bin` and refuses if it disagrees with the tail.

**Keep the stock PARAM somewhere safe.** It is the image you flash in download
mode. Without it there is no way back.

### 1. Back up what you are about to replace

From the 32-bit system, over adb as root:

```sh
adb shell su -c 'dd if=/dev/block/mmcblk0p8 of=/sdcard/PARAM-stock.bin bs=1M count=8'
adb pull /sdcard/PARAM-stock.bin
sha256sum PARAM-stock.bin
```

It must match the hash of the stock PARAM in the firmware you started from. If
it does not, stop — you are on a different build than this port was derived for.

### 2. Write the loader

```sh
# heimdall, from download mode
heimdall flash --PARAM dist/param.bin
```

or with Odin, as `PARAM` in the AP slot.

### 3. First boot

Expect one of exactly three things:

| what happens | meaning | what to do |
|---|---|---|
| the boot screen shows, then arm64 starts | it worked | continue |
| the stock Android boots normally | PARAM did not take, or the loader abstained | `heimdall flash --PARAM` again; check the hash |
| **the screen never changes** | **the loader hung before handing back** | **download mode → flash `PARAM-stock.bin`** |

The third row is the one that matters. It means the loader is wrong for this
bootloader — a wrong offset, a wrong sentinel, or a wrong block. Only the stock
PARAM gets you out.

> **This port has no rescue.** Upstream's rescue lives in `BOOT`/`RECOVERY` and
> restores a working loader by itself. It cannot be ported yet: its extent
> (`0x700000`) is not computable from the T815 image, and the rescue would not
> cover a *hanging* loader anyway. See `docs/RESCUE-T815.md` — including a
> correction to earlier advice that said it would.

### 4. If it hangs

```sh
heimdall flash --PARAM PARAM-stock.bin
```

If download mode does not come up either, the tablet is in the state the upstream
docs call *"not the one for this bootloader"*, and the recovery is the same
command once it is reachable. There is no other path.

---

## What must be true before step 2

- [ ] `dist/param.bin` exists and `manifest.json` records its hash
- [ ] `verify_logo.py` returns ACCEPTED
- [ ] `t815/safety_check.py` passes 9/9
- [ ] `dist/` was built by `t815/forge.py`, which refuses an unverified block
- [ ] `PARAM-stock.bin` is backed up and its hash matches the firmware
- [ ] you have a PC, a cable, and download mode demonstrably works **before**
      writing anything

That last point is not a formality. Test that download mode works by entering it
and leaving it *before* you need it in anger.

---

## What this gets you, and what it does not

If it works: the loader runs at every boot, starts an arm64 kernel from a CACHE
slot, and hands back to S-Boot when it has nothing to start. That is the entry
point for 64-bit. It is **not** a 64-bit Android — Android still needs
`mali_kbase`, gralloc, HWC and ION, none of which any arm64 kernel here has.

If it does not work: you flash the stock PARAM and you are where you started,
minus a Knox warranty bit.

Either way the Android system in `BOOT` is untouched by this step. The loader
lives in `PARAM` and abstains to it.
