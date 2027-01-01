# The SM-T815 loader: how it works and how to work with it

A production-ready port of bnuuyloader for the Samsung Galaxy Tab S2 9.7 LTE (`SM-T815` /
`SM-T815N0`, `gts210ltexx`), targeting S-Boot `T815N0KOS2CTJ3` (`Oct 15 2020 11:38:12`).

It combines:
- **From `t810/` (`gts210wifi`):** 9.7" `ANA38401` (`2048x1536` landscape) display geometry, splash tooling, and `5870 mAh` battery / `4350 mV` charger spec.
- **From `t715/` (`gts28ltexx`):** Shannon LTE modem (`modem_v1`, `RADIO`/`m9kefs1-3` safety rules, `cycle.sh` modem stop guard), Capella `CM36652` light/proximity sensor (`0017`, NOT `CS5032`), and `gts210_wm1814` headset jack detection preserving **AIF2 baseband voice routing** (`0018`).

## 1. Port Status (`SM-T815N0` / `T815N0KOS2CTJ3`)

| Component | Status | Notes |
|---|---|---|
| `sboot.bin` & `param-stock.bin` profiling | Verified | Static Capstone analysis + `sboot_profile.py` (`152,865` insns) + `sboot_calib.py` (`2` rounds, `36` decodes) |
| Production loader (`t815/loader/`, `T8L1`/`T8LR`) | Built & Emulator-verified | `build_kboot.py --prod --verify` (`kboot-t815.param`, `kboot-t815-splash.param`), `decode_and_draw` `2048x1536`, `kboot_cases.py` |
| Rescue patch (`t815/rescue/`) | Ported | `t815.paramrescue=1` (also fixes `^t715\.` regex leftover from `t810/`) |
| Kernel patch series (`t815/kernel/`, `0001..0020`) | Ported & `dtc`-checked | Includes `0009` `modem_v1`, `0017` `cm36652`, `0018` `gts210_wm1814` (AIF2), `0019` ASV guard, `0020` `gts210ltexx-hw.dtsi` |
| Installer & build helper (`t815/tools/`, `t815/build-arm64.sh`) | Ported & `bash -n` checked | `T815_TSSH`, `write_param_loader_only` safe tail handling, `CONFIG_CM36652=m` |
| Physical SM-T815N0 hardware boot | Pending | Confirm `t815.pit` + extract stock `boot.img` DTB before flashing |

## 2. Layout

- `t815/loader/` — S-Boot profiler, CVE-2026-21155 payload builder (`T8L1`/`T8LR`), `2048x1536` landscape splash tooling, stage-2 EL2 loader, Unicorn test suite (`preflight.py`, `kboot_cases.py`), and `dumps/` (user-supplied, never commit).
- `t815/rescue/` — `t815.paramrescue` initramfs rescue patch and guide.
- `t815/kernel/` — Linux 6.12 arm64 patches `0001..0020`, `dts/exynos5433-gts210ltexx-hw.dtsi`, `config/`, `smp/`, `test-kernel/`.
- `t815/tools/t815-arm64-install` — host installer over SSH (`T815_TSSH`).
- `t815/build-arm64.sh` — kernel container build script (`gts210ltexx`, `CONFIG_CM36652=m`).
- `t815/docs/` — `FINDINGS.md`, `PORTING-PLAN.md`, `GO-ARM64.md`.

## 3. Quick Start

```bash
cd t815/loader
python3 -I scripts/sboot_calib.py calibrate
python3 -I scripts/build_kboot.py --prod --name kboot-t815 --verify
python3 -I scripts/build_kboot.py --prod --geometry wide \
    --art art/splash-bnuuy-and-me.png --luma-floor 4 --chroma-floor 3 \
    --name kboot-t815-splash --verify
```

See [docs/PORTING-PLAN.md](docs/PORTING-PLAN.md), [docs/FINDINGS.md](docs/FINDINGS.md), and
[docs/GO-ARM64.md](docs/GO-ARM64.md) for full address tables, verification details, and hardware caveats.

## 4. Safety Rules

- **Never write** `BOOTLOADER`, `EFS`, `RADIO`, `m9kefs1-3`, or `BOTA`. The loader writes `PARAM` (first `7,340,032` bytes only when built from retail `param-stock.bin`) and `CACHE` slots only.
- **Stop Shannon modem services** (`shannond.service`, `shannon-loader.service`) before rebooting into test images (`cycle.sh` enforces this).
- **Exact SKU match:** Only flash loaders built from your own unit's full 8 MiB `PARAM` and matching `T815N0KOS2CTJ3` `sboot.bin`.
