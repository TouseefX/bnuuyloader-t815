# What remains, and how to close it

No hardware was used to produce anything here, and nothing here is ready to
flash. This file is the honest gap list.

---

## Blocker 1 — the S-Boot function table (the real work)

`t815/verify_sboot.py` proves the *layout*. It does not prove which address is
`malloc`, `boot()`, `load_file`, `jpeg_wrapper` or `put_pixel`. Section 2 of
`FINDINGS.md` shows why the T810 numbers cannot be borrowed: deltas scatter
across `-0x1CC` to `+0xC4`.

**How to close it, without guessing:**

1. **Anchor on strings.** The T815 binary has 1,841 NUL-terminated strings. A
   debug-format call site is recoverable by finding the code that loads the
   string's address. Example already located:
   `"androidboot.bootloader=%s"` at `0x23E4A5EC`, `"pit_update_bootloader_ota"`
   at `0x23E3F848`, `"eMMC Checksum is failed."` at `0x23E4BC64`. Each gives one
   verified function start.
2. **Propagate by call targets.** Once one function is anchored, every
   `bl` into it from elsewhere is a reference, and the callee's own `bl`
   targets are new anchors. This is a graph walk, not a guess — each edge is
   read out of the instruction stream.
3. **Sanity-check each with Unicorn.** `unicorn` 2.1.4 is installed. Map
   S-Boot's regions, call the candidate with benign arguments, and require it to
   return without faulting. A wrong address almost always faults immediately,
   which makes this a decent filter.

**Reality check:** step 3 needs a faithful model of S-Boot's hardware
(eMMC controller, PMIC, DECON). The reference projects did this for T810 and
T715 in Unicorn and it took real effort. Expect this to be the bulk of the work.

---

## Blocker 2 — the calibrated JPEG block

`build_jpeg()` in upstream places an 8x8 block at pixel `(3200, 168)` of a
`1310 x 3208` canvas, so that the decoder's own large-heap split lands where the
exploit needs it. That block is calibrated empirically *per bootloader*, because
it depends on the decoder's allocation sequence.

For T815:

- the canvas must be **`1536 x 2048`** (stock `logo.jpg` geometry), not
  `1310 x 3208`;
- `jpeg_heap_header_block.npy` must be re-solved against T815's `jpeg_wrapper`.

Neither has been done. This is where the Unicorn model of the JPEG path is
required.

---

## Blocker 3 — hardware you do not have

Stated once, plainly, because it gates everything above:

| needed | why | do you have it |
|---|---|---|
| a PC with USB | dump `param.bin` from the tablet, and write the crafted one back | **no** |
| Odin or Heimdall | the only writers for PARAM | **no** |
| working download mode | the only recovery if a write goes wrong | **no** |
| a second, expendable device | first boot of a new bootloader port is where it bricks | **no** |

The reference ports' own notes are blunt about the last row: the SM-T810 port is
still pending its physical first boot and has only been verified in Unicorn.

---

## What could be done from the tablet alone

Read-only, no flashing, genuinely useful:

```sh
# in TermOne Plus, no root needed
getprop ro.boot.bootloader      # confirm T815N0KOS2CTJ3  (done: matches)
getprop ro.boot.bl_update
ls -l /dev/block/by-name/       # confirm PARAM is mmcblk0p8 and readable
```

Reading `PARAM` (`mmcblk0p8`) to a file needs root. Writing it needs a PC.

---

## Recommended order

1. Finish the function table by string-anchoring + call-graph propagation
   (steps 1–2 above). This needs no hardware and no emulator.
2. Build the Unicorn model far enough to validate the anchors and to solve the
   JPEG calibration.
3. Only then produce a `param.bin`, and only on a device that can be recovered.

Skipping 1 or 2 does not save time. It moves the failure to a black screen with
no console — which on this device is unrecoverable.
