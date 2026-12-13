# T815 findings — what is proven, what is not

Target: `BL_T815N0KOS2CTJ3_CL13040262_QB35099354_REV02_user_low_ship`
(`sboot.bin` 1,895,184 B, SHA-256 `97cd00e2a4e01e06263f8e40baae8de80133e37628620c39508bb78308d36162`)

Every number below was derived from the bytes of that file. Nothing is copied
from the T810 or T715 ports except where it is labelled a *cross-check*.

---

## 1. The good news: the layout is the same shape, shifted

The SM-T815 is a third distinct S-Boot build. It is not byte-identical to the
SM-T810's `T810XXS2DTK2`, and it is not the SM-T715's. But its *structure* is the
same, and the shift is a single clean constant once you know where to look.

The decisive derivation is the vector table at file offset `0x1E000`. Its eight
`ldr pc, [pc, #0x14]` slots point at a literal pool holding **absolute link-time
handler addresses**:

```
[0x1e020] = 0x23e000e0
[0x1e024] = 0x23e00140
[0x1e028] = 0x23e001a0
[0x1e02c] = 0x23e00200
[0x1e030] = 0x23e00030
[0x1e034] = 0x23e00034
[0x1e038] = 0x23e00038
```

All seven sit in the `0x23E00xxx` page, so the vector table is at runtime address
`0x23E00000`, and therefore

```
runtime base = 0x23E00000 - 0x1E000 = 0x23DE2000
```

That is **identical to T810 and T715**. `_start` is at the same file offset
`0x1E07C` and begins with the same two PC-relative loads
(`0xe59fd1c8`, `0xe59ff1c8`). The instruction stream is essentially unchanged.

What moved is the **data and BSS region**, by exactly one constant:

| value | SM-T715 | SM-T815 | delta |
|---|---|---|---|
| `_start` literal `sp` | `0x23EC0110` | **`0x23ECC110`** | `+0xC000` |
| allocator sentinel | `0x23EC1048` | **`0x23ECD048`** | `+0xC000` |
| small sentinel | `0x23EC1058` | **`0x23ECD058`** | `+0xC000` |
| mode-flag base | `0x240C0848` | **`0x240CC848`** | `+0xC000` |

Four independent values, one constant. `verify_sboot.py` asserts this law — if a
future dump does not satisfy it, the script fails rather than proceeding.

The allocator split is found exactly once (`signature @ 0x251E0`,
`literals @ 0x251F0`), which is what the exploit needs: an ambiguous match would
mean an ambiguous bounds target.

The S-Boot memory map is unchanged and every constant is present in the T815
image at a sensible location:

| region | address | present in T815 |
|---|---|---|
| file buffer (1 MiB) | `0x24200000` | yes, `@ 0x25BF4` |
| JPEG decode buffer (12 MiB) | `0x24300000` | yes, `@ 0x3291C` |
| DRAM heap `B0` (2 MiB) | `0x24F00000` | yes, `@ 0x251F4` |
| `sec_log` ring (2 MiB) | `0x26000000` | yes, 7 refs |
| framebuffer | `0x67000000` | yes, 7 refs |
| `DECON_BASE` | `0x13800000` | yes, `@ 0x94D58` |

---

## 2. The bad news: the function table is NOT identical

This is the part that must not be glossed over. The reference ports hand the
exploit a list of S-Boot function addresses to return into. Those addresses do
**not** transfer. Mapping the T810 list onto the T815 binary and finding the
nearest real function entry (`push {..., lr}` = `0xe92d4xxx`) gives:

| function | T810 address | nearest T815 entry | delta |
|---|---|---|---|
| `printf` | `0x23E05928` | `0x23E05920` | `-8` |
| `malloc` | `0x23E071F8` | `0x23E07200` | `+8` |
| `find_part_by_name` | `0x23E083C8` | `0x23E08394` | `-0x34` |
| `load_file` | `0x23E0A664` | `0x23E0A650` | `-0x14` |
| `malloc_large` | `0x23E07350` | `0x23E072CC` | `-0x84` |
| `free` | `0x23E07374` | *same region as above* | — |
| `jpeg_wrapper` | `0x23E1485C` | `0x23E14920` | `+0xC4` |
| `decode_and_draw` | `0x23E14AA0` | *region* | — |
| `boot()` | `0x23E06B14` | `0x23E069C4` | `-0x150` |
| `put_pixel` | `0x23E13F78` | `0x23E13DAC` | `-0x1CC` |

The deltas are inconsistent (eight bytes one way, `+0xC4` the other, `-0x150`
elsewhere) because it is a different compile: functions were added, inlined, or
removed. **`0x23E07200` is not `malloc`.** It is the nearest function entry to
where T810's `malloc` was; the two cannot be assumed to be the same routine.

Consequence: **`return_target` (the allocator sentinel) is safe to take from the
scan, because it is a data address the allocator itself publishes. Every
*function* address the payload calls is not yet established for T815.**

---

## 3. What `return_target` actually is

Worth stating plainly, because it is easy to misread. The sentinel
`0x23ECD048` lives in S-Boot's data region (`0x23E00000`–`0x24000000`), **not** in
the JPEG decode buffer. That is correct, not a bug: it is the allocator's own
heap-list head, i.e. the value the overflowed block returns into. The port
therefore passes the *scanned* sentinel and never a hardcoded one.

---

## 4. Logo geometry differs from upstream's assumption

Upstream `build_jpeg()` hardcodes a `1310 x 3208` canvas (a portrait Tab S2
canvas), requiring artwork `1310` wide and `<= 2560` tall. The T815's stock
`logo.jpg` inside `param.bin` is:

```
size = 1536 x 2048, mode RGB, 92,426 bytes, tar data at 0x9F200
```

So the exploit logo must be rebuilt on a `1536 x 2048` canvas, and
`jpeg_heap_header_block.npy` — the calibrated 8x8 JPEG block that makes the
decoder produce the required heap split — must be **re-solved against the T815's
own `jpeg_wrapper`**. It is not transferable. This has not been done yet.

`param.bin` is a valid ustar archive with exactly one `logo.jpg` (29 members
total), and its logo data at `0x9F200` lies before `SBOOT_DATA_AT = 0x700000`,
consistent with the T810 PIT geometry.

---

## 5. Hardware identity, re-confirmed from firmware

`param.bin` carries `androidboot.bootloader=%s` as a format string, and the
running tablet reports `T815N0KOS2CTJ3`. The kernel string
`3.10.108-a11-mali15-o2-cma390` matches an `armv7l` build. **This bootloader is
32-bit; the exploit's job is to reach EL3 and hand off AArch64, not to replace
the bootloader.** That is unchanged from the reference ports.

---

## 6. Verification status

| claim | status |
|---|---|
| runtime base `0x23DE2000` | **proven**, from vector-table literals |
| `_start` at `0x1E07C` | **proven**, instruction shape matches |
| `sp = 0x23ECC110` | **proven**, literal read |
| sentinel `0x23ECD048` | **proven**, unique allocator match |
| `+0xC000` data-region shift | **proven**, 4 independent values |
| memory map unchanged | **proven**, all constants present |
| allocator split is reachable | **proven structurally**, unique match |
| 12 of 15 routine addresses | **established** — see `FUNCTABLE.md` |
| `load_file`, `load_logo`, `put_pixel` | **NOT established** |
| payload base address | **NOT established** |
| calibrated JPEG block | **NOT established** |
| exploit actually succeeds | **NOT established** — needs hardware |

The honest summary: the *scaffolding* for a T815 port is now derived and
self-checking. The part that makes it work — the function table and the
calibrated JPEG block — is open, and `docs/NEXT.md` says exactly how to close it
and what it costs.

Nothing in this repository has been run on hardware. It has not produced a
`param.bin`. It cannot yet.
