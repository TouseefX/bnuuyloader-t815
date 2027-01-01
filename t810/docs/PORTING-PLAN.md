# Porting Plan: SM-T715 (`gts28ltexx`) -> SM-T810 (`gts210wifi`)

This plan documents every verified architectural similarity, hardware difference, bootloader offset, partition layout, and component removal derived from:

- Stock `T810XXS2DTK2` firmware (`sboot.bin`, `param.bin`, `boot.img` rev04/05/06 DTBs, `recovery.img`, `system.img`)
- SM-T810 PIT (`t810.pit`, 25 partitions, `COM_TAR2LSI5410`)
- LineageOS 18.1 (`gts210wifi` `boot.img`, kernel 3.10.9+ symbols and DTBs)
- Prior downstream ARM32 Alpine Linux bring-up (`stage1_tp.img`)

No hardware register, address, voltage, or partition offset is guessed.

---

## 1. What Carries Over Unchanged from `t715/`

- **SoC & AArch64 Entry Principle:** Both SM-T715 and SM-T810 use the Samsung Exynos 5433 (`4x Cortex-A53 + 4x Cortex-A57`, no TF-A, no PSCI).
- **CVE-2026-21155 Heap-Overflow Mechanism:** `T810XXS2DTK2` `sboot.bin` contains the identical allocator tail signature (`sboot_util.py` matches uniquely with `heap_base = 0x24F00000` -> sentinel `0x23EC1048`) and the same S-Boot memory regions:
  - S-Boot runtime base: `0x23DE2000` (vector table `0x23E00000` at file offset `0x1E000`)
  - File buffer: `0x24200000..0x24300000` (1 MiB)
  - JPEG decode buffer: `0x24300000..0x24F00000` (12 MiB)
  - DRAM heap `B0`: `0x24F00000..0x25100000` (2 MiB)
  - Heap list head: `0x23EC1048`, small sentinel `0x23EC1058`, mode flag base `0x240C0848`
  - Kernel cmdline buffer: `0x240C36E0`
  - RAM log ring (`sec_log`): `0x26000000` (2 MiB), write counter `0x25FFFFFC`, magic `LOGM` at `0x25FFFFF8`
  - Framebuffer base: `0x67000000` (12 MiB), `DECON_BASE = 0x13800000`
- **EL3 Monitor & Non-PSCI SMP Bring-up:** Verified statically in `T810XXS2DTK2` `sboot.bin` (`0x0..0x1E000`):
  - `SMC 0x82000400` at file offset `0x8B3C`
  - `SYSRAM_NS = 0x0207B000`, `PMU = 0x105C0000`, C2 magic `0xFCBA0D10`
  - Kernel patches `0001`, `0002`, `0003`, `0005`, `0006`, `0010`, `0011`, `0013`, `0014`, and `0019` (with safe-mode default until physical `CHIPID2` fuses are read) carry over at the SoC/PMIC/charger layer.
- **Partition Layout (`t810.pit`):** Exact sector numbers and sizes match T715 for the Linux-touched partitions:
  - `PARAM` (`mmcblk0p8`): start sector `92160`, `16384` sectors (`8.00 MiB`); `SBOOT_DATA_AT = 0x700000` (`LOADER_BYTES = 7340032`); `logo.jpg` tar header at `0x98E00` (data `0x99000`)
  - `BOOT` (`mmcblk0p9`): start sector `108544`, `28672` sectors (`14.00 MiB`)
  - `RECOVERY` (`mmcblk0p10`): start sector `137216`, `32768` sectors (`16.00 MiB`)
  - `SYSTEM` (`mmcblk0p19`): start sector `409600`, `6144000` sectors (`3000.00 MiB`)
  - `CACHE` (`mmcblk0p20`): start sector `6553600`, `409600` sectors (`200.00 MiB`, `51200` 4 KiB blocks)
  - `USERDATA` (`mmcblk0p22`): start sector `7045120` (confirmed in `stage1_tp.img`: `DATA_PART=22`)

---

## 2. What Requires SM-T810-Specific Values (`T810XXS2DTK2` & Hardware Diff)

### 2.1 S-Boot (`T810XXS2DTK2`, `Nov 10 2020 03:17:43`) Shifts
- **Stack & False-Free Carve Target (+4 bytes):**
  - `_start` (`0x23E0007C`) initializes `sp = 0x23EC0114` (T715: `0x23EC0110`)
  - `BOOT_SP = 0x23EC001C`, `SAVED_LR = 0x23EC0018`, carve target `0x23EC000C`, false-free `size = 0xFFCA020C` (T715: `0xFFCA0208`)
- **Restored `boot()` State & Function Addresses:**
  - `r5 = 0x23E80010` (T715: `0x23E8000C`), kernel entry cell `0x23E56BBC` (T715: `0x23E56810`)
  - `printf = 0x23E05928`, `boot = 0x23E06B14` (call site `0x23E06B50`, hand-back `0x23E06B54`)
  - `malloc = 0x23E071F8`, `malloc_large = 0x23E07350`, `free = 0x23E07374`
  - `load_logo = 0x23E07CEC`, `find_part_by_name = 0x23E083C8`, `load_file = 0x23E0A664`
  - `jpeg_wrapper = 0x23E1485C`, `decode_and_draw = 0x23E14AA0`, `put_pixel = 0x23E13F78`
  - eMMC reader `0x23E179D0`, WP helpers `0x23E17CE8` (`pop {r3,r4,r5,pc}` at `0x23E17D30`) and `0x23E17D58`
- **Slot / Record Magic Isolation:** Use `T8K1` / `T8KR` in `t810/` so a T715 slot image can never be mistakenly loaded on T810.
- **Calibrated JPEG Block:** Re-solve `calibrated_block.json` in Unicorn against `T810XXS2DTK2`'s `jpeg_wrapper` (`0x23E1485C`).

### 2.2 Board Hardware Differences (`gts210wifi` rev06 vs `gts28ltexx` rev09)
- **Display Panel (`ana38401_qxga`, 9.7" 2048x1536 landscape native):**
  - Mainline DTS + panel driver replaces `s6e3ha2_qxga` (`1536x2048`).
  - `resolution = <2048 1536>`, `size = <197 147>` mm, `dsi-hs-clk = 896 MHz` (`0x380`), MIC enabled, h-porch `<1 1 1>`, v-porch `<15 1 1>`.
  - Power GPIO `gpf1-5` (no LDO25/37/39 on T810 S2MPS13), reset `gpb0-4`, TE `gpf1-3`, `TCON_RDY` `gpf1-6`, `TCON_INT` `gpf1-7`.
  - S-Boot `put_pixel` (`0x23E13F78`) reads `2048x1536` FB geometry at `0x23E68CD8` and rotates `1536x2048` portrait `logo.jpg` 90 deg CCW onto `2048x1536` landscape FB; wide `2048x2049` logos write `x >= 1536` below `0x67000000` (must be verified in Unicorn and kept safe).
- **Ambient Light Sensor:** `cs5032@1c` on `hsi2c_10` (`0x14de0000`) alongside `lsm6ds3@6b` and `yas537@2e` (not `cm36652@60` on `i2c@30`).
- **IMU / Mag Orientations:** `lsm6ds3` (`st,orientation = <1 0 1 0 1 1 1 1 0>`), `yas537` (`yas,orientation = <2>`).
- **Touch & Touchkeys:** `synaptics,rmi4@20` (`1536x2048`, 90 deg rotated vs `2048x1536` panel); `coreriver,tc300-keypad@20` (`tc350k_gts210_swap.fw`, carried over from `stage1_tp.img`).
- **Battery & Charger:** 5870 mAh cell, `4350 mV` (`0x10fe`) float voltage (not `4390 mV`), and T810's 48-point NTC thermistor table on ADC ch 2.
- **Hall / Haptic / Cameras / Wi-Fi+BT:**
  - `hall` flip cover on `gpa0-2`, `hall_accessory` on `gpa0-1`.
  - `haptic` (`isa1000a-vibrator`) disabled in stock T810 DTB.
  - Wi-Fi/BT BCM4358A3 (`gpj2-0`, `ttySAC3`, `gpd4-0`, confirmed in `stage1_tp.img`); stock firmware `bcm4358A3_V0096.0163.hcd` and `nvram_net.txt` (`BCM.samsung,gts210wifi.hcd` symlink).
  - Cameras S5K4H5 + S5K6B2 (`fimc_is_fw2_4h5.bin` SHA-256 `788827452b0b834864edf41190c5422d37a9f6db8b90cb0b5170b4148bb49a73`).

### 2.3 Linux Host Adaptation
- Replace Homebrew `/opt/homebrew/...` LLVM/LLD paths with `shutil.which` (`clang`, `ld.lld`, `llvm-objcopy`, `llvm-nm`, `llvm-objdump`).
- Replace macOS `shasum -a 256` / `md5 -q` / BSD `stat -f %z` / `df -g` with `sha256sum` / `md5sum` / `stat -c %s` / `df -BG` (with macOS fallbacks where helpful).
- Support native `x86_64` cross-compilation in `build-arm64.sh` / `kbuild-mainline.sh` instead of hardcoding `--platform linux/arm64` for compiler containers, and fix empty `.sha256` verification under GNU coreutils.

---

## 3. What Gets Removed Completely (LTE / Shannon Modem Stack)

SM-T810 is Wi-Fi-only (no CP firmware archive in `T810XXS2DTK2`; `RADIO`/`m9kefs*` PIT slots are unused):
- Delete `modem/`, `research/modem/`, `docs/hardware/MODEM.md`, `kernel/patches/t715-modem/`, `kernel/patches/t715-linkpm/`, `device/modem-*.sh`, `arm64/rootfs/pkg/{t715-modem,omatel-agent,omaphone,omamessages}/`, `arm64/rootfs/tools/stage-t715-modem`.
- Drop `0009-misc-modem_v1-build-on-arm64.patch` in `bnuuyloader-t810`.
- Remove `cp-shmem` / `cp-guard` reserved-memory, SPI4 modem node, WM1814 AIF2 baseband link and `VoiceCall.conf`, `t715-modem.conf`, `shannon-*` systemd overrides, sleep-script modem hooks, quick-settings modem/call/mobile-settings UI patches (`0010..0013` and `omamobile.call`), and the `modem` check in `arm64-health` + its test fixtures.
