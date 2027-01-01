# Porting Plan: SM-T810 (`gts210wifi`) + SM-T715 (`gts28ltexx`) -> SM-T815 / SM-T815N0 (`gts210ltexx`)

This plan documents every verified architectural similarity, hardware difference, bootloader offset, partition layout, and cellular/sensor restoration derived from:

- Provided `SM-T815N0` (`T815N0KOS2CTJ3`, Oct 15 2020 `11:38:12`) bootloader dumps (`sboot.bin`, `param-stock.bin`)
- Reference `SM-T810` (`T810XXS2DTK2`) 9.7" display/chassis/battery hardware specs in `t810/`
- Reference `SM-T715` (`T715XXU2CRH1`) Shannon LTE modem, `CM36652` ALS/prox, and `WM1814` AIF2 baseband audio in `t715/`

No hardware register, address, voltage, or partition offset is guessed. Items requiring a live `SM-T815` / `SM-T815N0` `boot.img` DTB or PIT dump before physical flashing are explicitly flagged.

---

## 1. What Carries Over Unchanged

- **SoC & AArch64 Entry Principle:** SM-T815, SM-T810, and SM-T715 all use the Samsung Exynos 5433 (`4x Cortex-A53 + 4x Cortex-A57`, no TF-A, no PSCI).
- **CVE-2026-21155 Heap-Overflow Mechanism:** `T815N0KOS2CTJ3` `sboot.bin` contains the identical allocator tail signature (`scan_sboot.py` finds 1 hit at file offset `0x251E0`):
  - S-Boot runtime base: `0x23DE2000` (vector table `0x23E00000` at file offset `0x1E000`)
  - File buffer: `0x24200000..0x24300000` (1 MiB)
  - JPEG decode buffer: `0x24300000..0x24F00000` (12 MiB)
  - DRAM heap `B0`: `0x24F00000..0x25100000` (2 MiB)
  - RAM log ring (`sec_log`): `0x26000000` (2 MiB), write counter `0x25FFFFFC`, magic `LOGM` checked at `0x23E049A8`
  - Framebuffer base: `0x67000000` (12 MiB, `2048x1536` XRGB8888), `DECON_BASE = 0x13800000`
- **EL3 Monitor & Non-PSCI SMP Bring-up:** Verified statically in `T815N0KOS2CTJ3` `sboot.bin`:
  - `SMC 0x82000400` literal at file offset `0x8B3C` (`0x82000401` at `0x8B40`)
  - Kernel patches `0001`, `0002`, `0003`, `0005`, `0006`, `0010`, `0011`, `0013`, `0014`, and `0019` (fail-closed ASV safe mode until on-device `CHIPID2` fuses are read) carry over identically.
- **Display & Chassis (from `t810/`):**
  - `ana38401_qxga` 9.7" `2048x1536` landscape panel (`197x147 mm`, `dsi-hs-clk = 896 MHz`, MIC on, h-porch `<1 1 1>`, v-porch `<15 1 1>`, power `gpf1-5`, reset `gpb0-4`, TE `gpf1-3`, `TCON_RDY` `gpf1-6`, `TCON_INT` `gpf1-7`).
  - Verified directly in `T815N0KOS2CTJ3` `sboot.bin` FB struct `0x23E7511C`: `{width=0x800, height=0x600, base=0x67000000}`.
  - 5870 mAh battery, `4350 mV` (`0x10FE`) float voltage, 48-point NTC thermistor spec on ADC ch 2 (cross-check against stock `SM-T815` DTB before tuning charging).
  - `synaptics,rmi4@20`, `tc300-keypad@20`, `hall`/`hall_accessory`, `bcm4358` Wi-Fi + `ttySAC3` BT, `lsm6ds3` + `yas537`.
- **Cellular LTE & Sensors (from `t715/` — NOT Wi-Fi-only `t810/`):**
  - `RADIO` and `m9kefs1-3` strings are present in `T815N0KOS2CTJ3` `sboot.bin` (`CP_CRASH` at `ani_upload_2_cp_crash.jpg`).
  - Restore `0009-misc-modem_v1-build-on-arm64.patch` (Shannon SS333 LTE modem over MIPI-LLI/SPI4).
  - Restore `0017-iio-light-cm36652-a-driver-for-the-Capella-CM36652-a.patch` (Capella `CM36652` RGB/proximity sensor at `0x60`, **NOT** `CS5032`).
  - Restore `0018-ASoC-samsung-gts210_wm1814-detect-the-headphones-and-.patch` preserving **AIF2 baseband voice routing** (`gts210-modem` codec-to-codec DAI).
  - Restore Shannon modem stop guard (`shannond.service` / `shannon-loader.service`) in `t815/loader/scripts/cycle.sh` (eFuse safety rule from `t715/`).

---

## 2. SM-T815N0-Specific Values (`T815N0KOS2CTJ3`)

### 2.1 S-Boot Shifts (+0xC000 BSS/data vs T715)
- `BSS_START = 0x23E8C000`, `BSS_END = 0x241A80B0` (`sboot_jpeg_emu.py` maps to `0x241B0000`)
- `heap_head` (`SENTINEL`) = `0x23ECD048`, `small_sentinel` = `0x23ECD058`, `mode_flag` = `0x240CC848`, `CMDLINE` = `0x240CF6E0`
- Initial `SP` (`0x23E0007C`) = `0x23ECC110`
- Stack trace `_start` (`0x23ECC110`) -> `0x23E036F4` (`-0x08`) -> `0x23E03608` (`-0x08`) -> `0x23E03AEC` (`-0x48`) -> `boot` `0x23E069C4` (`-0xA0`) -> `BOOT_SP = 0x23ECC018`, `SAVED_LR = 0x23ECC014`, carve target `0x23ECC008`, false-free `size = 0xFFCAC208`
- Restored `r5 = 0x23E8C00C`, `kernel_entry_cell = 0x23E569C0`
- `printf = 0x23E05848`, `boot = 0x23E069C4` (call site `0x23E06A00`, `HAND_BACK = 0x23E06A04`)
- `malloc = 0x23E070A8`, `malloc_large = 0x23E07200`, `free = 0x23E07224`
- `load_logo = 0x23E07C20`, `find_part_by_name = 0x23E081EC`, `load_file = 0x23E0A4E4`, `init_param_part = 0x23E0A650`
- `put_pixel = 0x23E13DF8`, `jpeg_wrapper = 0x23E146DC`, `decode_and_draw = 0x23E14920`
- `emmc_read = 0x23E17850` (direct DMA threshold `>= 0x25700000`)
- WP helpers: `0x23E17B68` (`pop {r3,r4,r5,pc}` at `0x23E17BB0`) and `0x23E17BD8`

### 2.2 `PARAM` Layout & Magic Isolation
- Provided `param-stock.bin` is `1,157,120` bytes (`0x11A800`), tar ends at `0x118200`.
- `logo.jpg` tar header is at **`0x9F000`** (data **`0x9F200`**, `92,426` bytes) — shifted vs T715/T810 (`0x98E00`).
- Partition size `0x800000` (8 MiB), `SBOOT_DATA_AT = 0x700000` (`LOADER_BYTES = 7,340,032`); zero-padded during build with `write_param_loader_only` enforced in `t815-arm64-install`.
- Slot / record magic isolation: **`T8L1`** (`0x314C3854`) / **`T8LR`** (`0x524C3854`) — distinct from `T7K1`/`T7KR` (T715) and `T8K1`/`T8KR` (T810).

### 2.3 LTE-Safe Memory Map
Keep S-Boot and loader windows isolated from any Shannon CP carveout (`cp-shmem` / `cp-guard`):
- `0x23DE2000..0x241B0000` (S-Boot), `0x24200000..0x25100000` (file/decode/heap), `0x25FFFFF8..0x26200000` (`sec_log` ring)
- `0x40003000` (`T8LR` handoff record), `0x42000000` (`KERNEL_AT`), `0x5F000000` (`DTB_AT`)
- `0x67000000..0x67C00000` (`2048x1536` XRGB8888 FB), `0x90000000..0x90020000` (EL2 page tables + stack)
- Exact `cp-shmem` / `cp-guard` `reg` ranges remain disabled/placeholder in `t815/kernel/dts/exynos5433-gts210ltexx-hw.dtsi` until extracted from a stock `SM-T815` / `SM-T815N0` `boot.img` DTB.

---

## 3. Linux Host Adaptation
- Uses `shutil.which` for `clang`, `ld.lld`, `llvm-objcopy`, `llvm-nm`, `llvm-objdump` (verified with Ubuntu `clang 18.1.3` + `lld` + `llvm`).
- Uses `sha256sum` / `stat -c %s` with macOS fallbacks in `cycle.sh` and `t815-arm64-install`.
- `build_kboot.py` auto-resolves `dumps/param-stock.bin`, `dumps/param.bin`, or `dumps/PARAM-mmcblk0p8.bin`.
- `t815/rescue/` fixes the leftover `^t715\.` regex bug from `t810/` to `^t815\.`.
