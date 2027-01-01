# Findings: S-Boot on the Galaxy Tab S2 9.7 LTE (SM-T815 / SM-T815N0) and the path to AArch64

Static analysis and Unicorn emulation findings for `SM-T815N0` (`T815N0KOS2CTJ3`, Oct 15 2020
`11:38:12`), combining `t810/`'s 9.7" `ANA38401` panel/battery layout with `t715/`'s Shannon LTE
modem, `CM36652` ALS/prox, and `WM1814` AIF2 baseband routing.

| Tag | Meaning |
|---|---|
| **[static]** | Read directly from `T815N0KOS2CTJ3` `sboot.bin` or `param-stock.bin` via Capstone disassembly / binary inspection. |
| **[emulator]** | Verified in Unicorn against `T815N0KOS2CTJ3` `sboot.bin` (`sboot_calib.py`, `build_kboot.py --prod --verify`, `kboot_cases.py`, `decode_and_draw`). |
| **[ref-t810]** | 9.7" panel / battery reference spec carried from `t810/` (`T810XXS2DTK2` DTB); cross-check against stock `SM-T815` DTB before flashing. |
| **[ref-t715]** | Exynos 5433 / Shannon LTE / `CM36652` / `WM1814` AIF2 reference behavior carried from `t715/`. |

## 1. The `T815N0KOS2CTJ3` dumps

| Item | Value | Tag |
|---|---|---|
| Firmware string | `SM-T815N0:KOR:OPEN:%d:T815N0KOS2CTJ3` (`Oct 15 2020` `11:38:12`) | [static] |
| `sboot.bin` | `1,895,184` bytes (`0x1CEB10`), SHA-256 `97cd00e2a4e01e06263f8e40baae8de80133e37628620c39508bb78308d36162`, load base `0x23DE2000` | [static] |
| `param-stock.bin` | `1,157,120` bytes (`0x11A800`), SHA-256 `08ea259846dc2c97de0d1a684e11c738f5944fa96570b39f13a8098463a53d28`, tar end `0x118200` | [static] |
| `logo.jpg` in `param-stock.bin` | Header at `0x9F000`, data at `0x9F200`, size `92,426` bytes (`0x1690A`) | [static] |
| EL3 monitor | `SMC 0x82000400` literal at file offset `0x8B3C` (`0x82000401` at `0x8B40`) | [static] |
| LTE markers in S-Boot | `RADIO` (1 hit, `0x68F78`), `m9kefs` (3 hits, `0x68C5C`), `CP_CRASH` (`ani_upload_2_cp_crash.jpg`) | [static] |
| Display FB struct (`0x23E7511C`) | `width = 2048` (`0x800`), `height = 1536` (`0x600`), `fb = 0x67000000`, `DECON_BASE = 0x13800000` | [static] |
| `put_pixel` (`0x23E13DF8`) | Writes `fb[2048 * (1535 - x) + y]`: rotates portrait `1536x2048` 90 deg CCW onto `2048x1536` landscape FB; `x >= 1536` writes `0x66C00000..0x66FFFFFF` below FB | [static] |
| `sec_log` ring | Base `0x26000000` (2 MiB), write counter `0x25FFFFFC`, `LOGM` magic init at `0x23E049A8` | [static] |

## 2. `T815N0KOS2CTJ3` S-Boot memory map and functions vs T810 / T715

| Symbol | SM-T715 (`T715XXU2CRH1`) | SM-T810 (`T810XXS2DTK2`) | SM-T815N0 (`T815N0KOS2CTJ3`) | Notes |
|---|---|---|---|---|
| Allocator tail hit | (matched) | (matched) | file `0x251E0` | `heap_base = 0x24F00000` |
| `BSS_START` / `BSS_END` | — | `0x23E80000` / `0x241B0000` | `0x23E8C000` / `0x241A80B0` | `+0xC000` BSS shift |
| `heap_head` (`SENTINEL`) | `0x23EC1048` | `0x23EC1048` | `0x23ECD048` | `+0xC000` |
| `small_sentinel` | `0x23EC1058` | `0x23EC1058` | `0x23ECD058` | `+0xC000` |
| `mode_flag` | `0x240C0848` | `0x240C0848` | `0x240CC848` | `+0xC000` |
| `CMDLINE` | `0x240C36E0` | `0x240C36E0` | `0x240CF6E0` | `+0xC000` |
| Initial `SP` (`0x23E0007C`) | `0x23EC0110` | `0x23EC0114` | `0x23ECC110` | `+0xC000` vs T715 |
| `BOOT_SP` / `SAVED_LR` | `0x23EC0018` / `0x23EC0014` | `0x23EC001C` / `0x23EC0018` | `0x23ECC018` / `0x23ECC014` | depth `-0xF8` |
| Carve target / `F.size` | `0x23EC0008` / `0xFFCA0208` | `0x23EC000C` / `0xFFCA020C` | `0x23ECC008` / `0xFFCAC208` | `NEED = 0x200` |
| Restored `r5` | `0x23E8000C` | `0x23E80010` | `0x23E8C00C` | verified in `boot` prologue |
| `kernel_entry_cell` | `0x23E56810` | `0x23E56BBC` | `0x23E569C0` | loaded at `0x23E06AB8` |
| `printf` | `0x23E05820` | `0x23E05928` | `0x23E05848` | [static] |
| `boot` | — | `0x23E06B14` | `0x23E069C4` | call `0x23E06A00`, `HAND_BACK = 0x23E06A04` |
| `malloc` / `malloc_large` / `free` | `0x23E07080` / `0x23E071D8` / `0x23E071FC` | `0x23E071F8` / `0x23E07350` / `0x23E07374` | `0x23E070A8` / `0x23E07200` / `0x23E07224` | [static] / [emulator] |
| `load_logo` | `0x23E07B74` | `0x23E07CEC` | `0x23E07C20` | [static] |
| `find_part_by_name` | — | `0x23E083C8` | `0x23E081EC` | [static] |
| `load_file` | `0x23E0A4BC` | `0x23E0A664` | `0x23E0A4E4` | [static] |
| `init_param_part` | — | `0x23E0A7D0` | `0x23E0A650` | [static] |
| `put_pixel` | — | `0x23E13F78` | `0x23E13DF8` | `2048x1536` rotate 90 deg CCW |
| `jpeg_wrapper` | `0x23E14694` | `0x23E1485C` | `0x23E146DC` | [static] / [emulator] |
| `decode_and_draw` | `0x23E148D8` | `0x23E14AA0` | `0x23E14920` | [static] / [emulator] |
| `emmc_read` | `0x23E17808` | `0x23E179D0` | `0x23E17850` | direct DMA `>= 0x25700000` |
| WP helper 1 / 2 | `0x23E17B20` / `0x23E17B90` | `0x23E17CE8` / `0x23E17D58` | `0x23E17B68` / `0x23E17BD8` | `pop {r3,r4,r5,pc}` at `0x23E17BB0` |
| Slot / record magic | `T7K1` / `T7KR` | `T8K1` / `T8KR` | `T8L1` / `T8LR` | isolated per SKU |
| `param` `logo.jpg` hdr | `0x98E00` | `0x98E00` | `0x9F000` | data at `0x9F200` |

## 3. Unicorn Verification Summary (`T815N0KOS2CTJ3`)

- `sboot_profile.py`: decoded 24x16 test JPEG in `152,865` instructions (`741` distinct blocks).
- `sboot_calib.py calibrate`: converged in 2 rounds (`36` decodes), heap head `00 00 00 00 00 00 00 00 00 00 01 00 00 00 22 24 24 24`.
- `build_kboot.py --prod --name kboot-t815 --verify`: *pending completion of verification run*.
- `build_kboot.py --prod --geometry wide --art art/splash-bnuuy-and-me.png --luma-floor 4 --chroma-floor 3 --name kboot-t815-splash --verify`: *pending completion of verification run*.
- `decode_and_draw` (`2048x1536` landscape FB rotation check) & `kboot_cases.py` (`27/27`): *pending completion of verification run*.

## 4. Hardware Caveats & Architecture Notes

- **SKU variant:** The supplied `sboot.bin` is **`SM-T815N0`** (Korean LTE, `T815N0KOS2CTJ3`), NOT international `SM-T815` (`T815XXU2...`). International SM-T815 units have different S-Boot builds and must be re-profiled before flashing.
- **Retail `param-stock.bin`:** Only `1,157,120` bytes (missing the `0x700000` live S-Boot environment). `t815-arm64-install` enforces `write_param_loader_only` (`7,340,032` bytes) when the image tail is zero-padded; always dump full 8 MiB `mmcblk0p8` from your own tablet before flashing.
- **Shannon LTE safety:** Never write `RADIO` or `m9kefs1-3`. `cycle.sh` stops `shannond.service` and `shannon-loader.service` before test reboots because CP boot programs eFuses.
- **Stock DTB extraction needed:** Extract exact `cp-shmem` / `cp-guard` reserved-memory nodes, `cm36652@60` I2C bus/GPIOs, `ana38401` panel GPIOs, and 48-point NTC thermistor curve from a live `SM-T815N0` `boot.img` DTB, plus confirm `t815.pit` sector offsets match `PARAM=92160` / `CACHE=6553600` before flashing.
- **Upstream architecture:** Sections on RAM log ring persistence, CVE-2026-21155 heap-carve mechanics, EL2 handoff, non-PSCI SMP, watchdog failure path, and MCT fallback follow `t810/docs/FINDINGS.md` and `t715/docs/FINDINGS.md`.
