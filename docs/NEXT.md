# What remains, and the honest cost of each

`t815/build.py` prints this list and refuses to produce anything until it is
empty. Nothing here is a formality — each item is a real blocker.

---

## Closed

- **S-Boot constants** — runtime base, stack, sentinel, memory map. Proven from
  the vector table's own literals. `t815/verify_sboot.py`.
- **The allocator** — core, `malloc`, `free`, heap init, in full.
- **`boot` and the hand-off sequence** — `0x23E069C4`, with the exact register
  state it hands to the kernel.
- **`find_part_by_name`**, `printf`, `clear_framebuffer`.
- **The whole exploit path** — `do_download` → `load_logo` → `scr_draw_image` →
  `load_file` → `image_decode` (`0x23E14920`) → `jpeg_parse` (`0x23E146DC`),
  every link read out of the code. (An earlier, wrong identification of these is
  retracted in `RETRACTION.md`.)

## Open

### 1. ~~The payload base address~~ — CLOSED

**`0x24300000`, proven.** `jpeg_parse` loads it at `0x23E14844`
(`ldr r3,[pc,#0xd0]`) and stores it into the context at `0x23E14850`
(`str r3,[r5,#0x28]`). The blit reads the same field back at `0x23E14870`
(`ldr ip,[r5,#0x28]`) alongside the stride at `[r5,#0x10]` and indexes rows with
`mla r3, lr, r3, ip`. So the decoded image is written at
`0x24300000 + row*stride + col` — the start of the 12 MiB decode buffer.

That also proves the T810's `0x24100000` wrong for this device, which is what
`verify_logo.py` had already caught by range check.

### 1b. The context layout — CLOSED

`jpeg_parse` writes ten fields into the `0x2C`-byte context `image_decode`
allocates:

```
+0x00 width      +0x04 height    +0x08 file buffer   +0x0c format
+0x10 stride     +0x14 ?         +0x18 ?             +0x1c 0
+0x24 0          +0x28 output base (0x24300000)
```

### 2. `put_pixel` and the framebuffer stride

`clear_framebuffer` (`0x23E13E98`) and `fill_rect` (`0x23E14254`) are found;
the single-pixel writer and the stride constant are not. Lower priority — the
payload does not need them to reach EL3.

**Cost:** small. Both are readable from `clear_framebuffer`'s geometry block at
`0x23E7511C` (width `0x800`, height `0x600`, base `0x67000000`).

### 3. The calibrated JPEG block

`build_jpeg()` in upstream places an 8x8 block at a specific pixel so that the
decoder's own large-heap split lands where the exploit needs it. This is
calibrated *per bootloader* because it depends on the decoder's exact allocation
sequence.

For T815 the canvas must be **`1536 x 2048`** (the stock logo geometry), not
upstream's `1310 x 3208`, and the block must be solved against `0x23E142A4`.

**What it needs:** a Unicorn model of `0x23E142A4`'s allocation sequence, then a
search over block values. This is the hardest static step and the one the
reference ports did in Unicorn.

**Cost:** high. This is the real work.

### 4. Hardware

| needed | why | available |
|---|---|---|
| PC with USB | dump and write `param.bin` | **no** |
| Odin / Heimdall | the only PARAM writers | **no** |
| download mode | recovery if a write goes wrong | **no** |

The reference ports' own notes are blunt: SM-T810 is still pending its physical
first boot and has only been verified in Unicorn.

---

## What can be done on the tablet alone

Read-only, no flashing:

```sh
getprop ro.boot.bootloader      # confirmed T815N0KOS2CTJ3
ls -l /dev/block/by-name/       # confirms PARAM is mmcblk0p8 and readable
```

Reading `PARAM` to a file needs root. Writing it needs a PC.

---

## Order of work

1. **Payload base address** — static, no hardware, unblocks the build layout.
2. **The eMMC/partition function cluster** — static, closes items 2.
3. **Unicorn model of the decoder** — the calibrated block, item 3.
4. **Only then** produce a `param.bin`, on a device that can be recovered.

Skipping 1–3 does not save time. It moves the failure to a black screen with no
console, on a device with no way back.
