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
```

The dump will be **8,388,608 bytes** (the whole partition) and its whole-file sha256 will
**not** match `param-stock.bin` (1,157,120 bytes, which ends where the tar ends). That is
expected and is not a problem. Compare it the right way instead:

```sh
python t815/compare_param.py /sdcard/PARAM-stock.bin param-stock.bin
```

It walks both tar archives and reports, member by member, which ones differ. **Every
member except `logo.jpg` must be identical.** `logo.jpg` is allowed to differ: measured on
a real T815, that member was 96,953 bytes against the factory 92,426, differing only in
the "POWERED BY android" wordmark -- the device re-saved its own logo. That is also the
clearest evidence that PARAM is not signature-checked, since a modified member booted.

If any member *other* than `logo.jpg` differs, **stop** -- you are on a different build
than this port was derived for.

Two things in the dump are expected and are not corruption:

- **zeros from the end of the tar to `0x700000`** -- the partition is 8 MiB and the
  archive is 1.1 MiB.
- **a second `j4fs` header at `0x700000`** (exactly `LOADER_BYTES`) holding
  `console=ram loglevel=4`. That is the bootloader's own saved environment, written by
  S-Boot when it boots a kernel. The factory image does not contain it, and every tablet
  that flashed that factory image booted -- so its absence is proven harmless and S-Boot
  regenerates it. A flash **will** zero it, which is why this is written down.

You need root for this. If you do not have it, you do not have a backup, and without a
backup the only recovery is the firmware image you started from.

---

## 3. Write the probe

```sh
heimdall flash --PARAM param.bin
```

or with Odin: put `param.bin` in the **PARAM** slot and flash.

### Before you tick anything in Odin

An Odin that "allows everything" almost always means one box is checked: **Nand Erase
All**, sometimes labelled "Erase all". **Leave it off.** It erases *every* partition
instead of writing the one you selected, which on this tablet can take the PIT, the EFS
and the serial-number partitions with it -- turning a flash that cannot fail into a
device that cannot be recovered. It is not needed to write PARAM.

Safe set for this job: **Auto Reboot on**, **F. Reset Time** optional, **Nand Erase All
off**, **Re-Partition off**, and **only the PARAM slot filled**. Nothing in AP, BL, CP
or CSC.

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

---

## 7. Can this be done without a PC?

**Not today, and the reason is measured rather than assumed.**

The tablet cannot flash itself, because:

- **S-Boot cannot read a file.** Strings and imports in `sboot.bin` contain **0**
  occurrences of `fopen`, `fread`, `mount`, `vfat`, or `FAT`, and `PARAM` has no path
  string at all -- `read_param_file` addresses it by partition id from the PIT. There is
  no "drop `param.bin` on a microSD and let the bootloader pick it up" path. It does not
  have a filesystem to find the file with.
- **`ODIN MODE (SDCARD)` does not help.** That label is chosen by reading a register at
  `0x20000000` (`movw r3, #0x9633 / movt r3, #0x6626 / ldr r0, [r2]`), so it is a
  factory wiring state, not a card you can prepare. It selects which banner is printed.
- **Download mode is a USB device, not a host.** The port must look like a phone to
  something else. A tablet cannot be both ends of the same cable, so anything running
  *on* this tablet -- Termux, an app, a script -- cannot reach download mode at all.
- **The write needs an unlocked raw block write**, which means download mode or root.
  There is no root, and the way to root it is itself an Odin/heimdall flash.

### What the minimum is

Not "a PC" -- **any USB host**. `heimdall` runs on Linux, BSD and macOS, so this is one
command on almost any computer, including a Raspberry Pi:

```sh
heimdall flash --PARAM param.bin
```

Odin needs Windows. Both are a ten-minute loan if you do not own either.

### The TV box with an Odin app

**Confirmed working on this setup** by the owner: the box is a USB host and its Odin app
has flashed this tablet before. That makes it a real option, not a guess -- which means
the tablet may never need a PC at all.

Two things to settle with it, in this order, before the probe:

1. **Nothing destructive is ticked.** "Allows everything to be flashed" is the setting
   that lets you write PARAM without a signature check -- which is what this exploit
   needs. It is usually Nand Erase All / Erase all, and that same box erases *every*
   partition. Use the app's normal flash, PARAM slot only, erase off. See the safe set
   above.
2. **Prove the way back with the app you will use to recover.** Flash the stock
   `param.bin` from the firmware-input release to PARAM *first* and let the tablet boot.
   If that boots and shows the normal Samsung logo, the box has written PARAM correctly
   and the recovery path is exercised -- not assumed. Only then flash the probe.

That round trip is the whole safety margin: if the same app, same cable and same slot
can write the stock image and the tablet boots, then a bad probe costs one more flash
of the same stock image.

### If you flash with no way back

Two facts bear on how bad that is, both measured:

- **Download mode is offered before the logo is loaded.** `do_download` runs at
  `0x23E02C18` and `load_logo` at `0x23E02D00`, so a PARAM image that misbehaves
  misbehaves *after* the device has already offered a download session. A bad PARAM
  does not usually destroy the way back in.
- **PARAM is format-checked and not signature-checked**, so the bootloader will accept a
  wrong image rather than reject it. Nothing will stop you; the hash check in step 1 is
  the only thing that will.

That combination means flashing without a host is survivable but undignified: you would
be able to *reach* download mode and unable to *use* it until you found a host. So do the
probe in the same session as a host you have already seen enumerate the tablet.

---

## 8. A flaky charging port

If the port passes current but the tablet reports it is not charging, the charger
*detection* circuit (MUIC) is not seeing VBUS even though the pins conduct. That is a
real risk for flashing, and S-Boot states it in its own strings:

| string in sboot.bin | what it gates |
|---|---|
| `%s: voltage(%d) is too low to boot, power off` | low battery -- it powers off instead of booting |
| `%s: charger is not detected, power off` | no VBUS seen on the charger path |
| `%s: charger is not on(%d), try again` | retry loop on charger state |
| `%s: power removed and power off!` | power loss mid-session |
| `%s: battery is ok, charger boot, waiting %dms and check again` | wait for the charger |

So the failure modes are concrete:

- **A low battery boots nothing.** If the tablet "thinks it's not charging", it may not
  actually be charging, and once the cell drops under the boot threshold it will power
  off instead of entering download mode. Charge it fully first, and check the
  percentage in Android.
- **Power loss mid-write corrupts PARAM.** The write is only 1.19 MiB and takes
  seconds, but the cable being loose is the thing that interrupts it. Tape the plug,
  do not touch it, and keep the tablet still.
- **Download mode itself is the test.** Entering it and seeing Odin enumerate the
  device proves the data lines still work and that S-Boot passed its own power gate.
  Do that before flashing anything -- it costs nothing and it is the answer to both
  open questions.

If Odin never sees the device in download mode, the port cannot carry data and there
is nothing to flash from. If it does, the probe is one short, safe write.

---

## 9. Which slot? (Odin's AP / BL / CP / CSC names)

Standard Odin has **no PARAM slot**. Those four buttons are for flashed firmware
packages, and the file inside the package is what names the partition: `sboot.bin` in a
BL tar goes to BOOTLOADER, `boot.img` goes to BOOT, and so on. **Odin maps by the file
name inside the tar, not by the button you press.**

So there are two ways to write PARAM from Odin:

**a. A tar whose member is named `param.bin`, put in AP**

**Get it from GitHub: Actions -> flash-tar -> Run workflow -> artifact `flash-tars-both`.**
That artifact has `param.tar` (the probe) and `param.tar.md5`. Nothing is built on your
machine.

Or build it yourself from any `param.bin` with `t815/wrap_tar.py`:

```sh
python t815/wrap_tar.py param.bin --out dist
```

To wrap **your own stock dump** (so you can flash it back), the same tool takes the
8 MiB partition dump directly:

```sh
python t815/wrap_tar.py PARAM-stock.bin --out . --name STOCK
```

That writes `STOCK.tar` (one member, `param.bin`, 8,396,800 bytes) and
`STOCK.tar.md5`. Flash it in **AP**, same as the probe.

Do not use `BL` for this. `BL` is the bootloader slot and carries the signature and
version checks that go with it.

**b. A "PARAM" slot, if your TV-box app has one**

Some Odin builds (and most Android ports) expose every partition as a named slot. If
yours lists **PARAM**, put the raw `param.bin` there directly and skip the tar.

### Hashes to check before you press start

```
param.bin (probe)   3b8f88850f90b18a73ab0ace42316b3ed2219762d8a1ceac2987a2564aec7628
param.tar           md5 dcbe075d16dc5c73c2228c615b01ac22
param.tar.md5       same tar with that md5 appended

param.bin (stock)   08ea259846dc2c97de0d1a684e11c738f5944fa96570b39f13a8098463a53d28
stock tar (from CI)  md5 ff07693802b9f95912814489c3c0aece
```

**Important:** an image built from *your own dump* has a different hash
(`a5d41646eb3748155a4cce45b24dbec37242bae151c2d3068e1bd4939265fb9d`) because your tablet
re-saved its `logo.jpg`. Both are legitimate; check against the `manifest.json` that
ships with the file you are about to flash.

### If your app only offers AP / BL / CP / CSC and nothing else

Then use `PARAM.tar` in **AP** -- or fall back to `heimdall flash --PARAM param.bin`,
which takes the partition name directly and never needed a slot.

---

## 10. Eros Flash Tool (the app on the TV box)

Eros (Gabriel2392/ErosFlashTool, v1.8.0) is an Android reimplementation of Odin that
talks the Odin3 protocol over USB-OTG. It has **BL, AP, CP, CSC, UMS** slots and, per
its changelog, *"Switched back to Odin-like look"*. It has **no PARAM slot**.

It does not flash a slot named PARAM, but it does read the partition name from the
member inside a tar -- which is what `dist/PARAM.tar` is built for:

**Put `dist/PARAM.tar` in the AP slot.**

- Its one member is named `param.bin`, so Eros writes that member to the partition
  called PARAM.
- **Do not put it in BL.** BL is the bootloader slot: it carries the bootloader
  revision check and the signature flow. PARAM is not a bootloader partition, and this
  image is not signed.
- **Do not use the MD5 Check toggle as a safety gate.** Eros is an Odin3-protocol
  tool, and `sboot.bin` has `pit_check_signature` / `pit_check_system_signature` but
  none for PARAM -- that is the whole reason the exploit works. Eros will not be
  checking a signature on this image, so the hash check in step 1 is still the only
  guard. Use its **MD5 Check** only to confirm the tar downloaded intact.

### Settings on Eros

- **Auto Reboot** -- on is fine, or off if you want to watch the screen.
- **Userdata Erase / Repartition / TFlash** -- off. Not needed for a PARAM write.
- Load **only AP**. Nothing in BL, CP, CSC.

### The test to do first, in Eros

1. Put `PARAM.tar` (the **stock** one, built from the firmware-input release) in AP,
   flash, and let it boot -- the tablet should show its normal logo.
2. If it does, Eros has written PARAM correctly and your recovery path is proven with
   the exact app you will use.
3. Only then flash the probe tar.

Note that Eros's own README says devices older than 2016 were "not brickable via
software in our tests" and got no special support; that is about EUB/unbricking modes,
not about the plain Odin3 flashing path, which is what this is. Still true: the probe
cannot hang this tablet.

---

## 11. Why this tablet's PARAM differs from the factory one

Measured from the two tars, not guessed. Every one of the 29 members in the dump
carries an mtime of **2016-09-20 01:22:27** (adv-env.img at :28). Every member of the
factory package carries **2020-10-15 02:38:15**. And the bootloader running on the
tablet reports itself as

```
Samsung S-Boot 4.0 for SM-T815N0 (Oct 15 2020 - 11:38:12)
BOOTLOADER VERSION : T815N0KOS2CTJ3
```

-- the same 2020 build as `sboot.bin` in the BL package.

So the picture is:

- **The bootloader was updated to the 2020 build** and that is what runs.
- **PARAM was not rewritten by that update.** Its contents date from a 2016-09-20
  package -- four years earlier. S-Boot has `pit_update_bootloader_ota`, so an OTA can
  refresh the bootloader without touching PARAM, and that is the consistent
  explanation: the 2020 bootloader sits on a PARAM that was written by an earlier
  firmware.
- That is why only `logo.jpg` differs: the older package's boot logo is the old
  "POWERED BY android" wordmark, and the 2020 one uses a smaller restyled mark. The
  pixel diff is the wordmark and nothing else (rows 1762..1918, 1.3% of the image).

**Does it matter for this port? No.** `compare_param.py` reports all members except
`logo.jpg` identical, so every constant this port derived (runtime base, the allocator
sentinel, the geometry) still applies to this tablet.

Two things it does tell us, both useful:

- **PARAM is not version-locked and not signature-checked.** A 2016 PARAM has been
  booting under a 2020 bootloader on this very tablet. That is the premise of the
  exploit, seen in the wild rather than only in the disassembly.
- **A bootloader update leaves PARAM alone**, so a PARAM left over from an older
  firmware is normal, not a sign of tampering.

---

## 12. Why the official BL package contains a param.bin too

Because a BL package is not "the bootloader binary" -- it is an **Odin package of
several partition images**, and this one happens to include `param.bin`:

```
BL_T815N0KOS2CTJ3_CL13040262_QB35099354_REV02_user_low_ship.tar.md5
  sboot.bin   1,895,184 bytes   -> BOOTLOADER
  param.bin   1,157,120 bytes   -> PARAM
```

Odin/Eros route every member to its partition **by the member name**, not by the slot
button. The slot is only the file picker, plus the extra checks that belong to that
class of image:

- **BL** is for a package that contains a bootloader binary. It applies the bootloader
  revision (`SW REV CHECK`) and signature path to `sboot.bin`.
- **AP** accepts an arbitrary package. It is the general-purpose slot.

So both facts are true at once:

- A **full stock BL package** goes in **BL** -- it contains `sboot.bin` and `param.bin`
  and Odin writes both. This is also a legitimate stock restore for PARAM, since it
  overwrites it with the factory 2020 `param.bin`.
- **Our tar contains only `param.bin`**, no bootloader, and it is not signed. It goes
  in **AP**. Putting it in BL would ask the BL path to treat a lone PARAM member as a
  bootloader package, which is the wrong check for the wrong thing.

Confirmed in `sboot.bin`: the signature strings are `Verify_Binary_Signature`,
`pit_check_signature`, `pit_check_system_signature`, `SECURE CHECK FAIL : (%s)` and
`%s (%s) does not have a signature.` -- and for PARAM there is only a **format** check
(`old j4fs param` / `new ustar param`), no signature check. That is consistent with the
owner's 2016 PARAM having booted under the 2020 bootloader untouched.

**So: AP for our single-member tar. BL only for a full BL package that carries
sboot.bin.**

---

## 13. The probe's picture must be visible, or it cannot be judged

A black probe and "the bootloader ignored PARAM" look the same on screen: both are a
dark panel. The probe has to be a picture that can only be there if S-Boot decoded it.

`tools/testcard.py` draws one: three vertical bars, red / green / blue at level 120,
1536 x 2041. Two constraints fix the design, both measured:

- **It must stop at row 2041.** Rows 2041..2048 are the trap block (columns 0..7). An
  image pasted over them destroys the forged header.
- **The JPEG must end before 0x20000** (131,072 bytes) at quality 100 / subsampling 0.
  Bright hard-edged bars do not fit: red/green/blue at 255 was 148,448 bytes and the
  builder refused it. At level 120 it is about 91 KB and fits with room.

To build it in CI: **Actions -> build-param -> Run workflow**, `mode: probe`,
`picture: testcard`. That is the default now. The artifact is `param-probe`.

Expected on screen, and what each result means:

| what you see | meaning |
|---|---|
| three vertical bars, red / green / blue | the wide 2048x2049 decode worked on this device |
| the normal Samsung boot logo | PARAM was not used (wrong slot or the flash did not take) |
| a dark/black panel, then a boot | no decode: the loader never reached the picture |
| nothing at all, no boot | the write did not land, or the battery gate stopped S-Boot |

The probe still carries no executable code: the trap block is zeroed and the loader at
0x20100 cannot be reached. It can only change what is drawn, not what runs.
