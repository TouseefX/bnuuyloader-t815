# Passing a Galaxy Tab S2 9.7 LTE (SM-T815 / SM-T815N0) to arm64 Omarchy

> **SM-T815 (`gts210ltexx` / `T815N0KOS2CTJ3`) Port Note:** Built from the verified `T815N0KOS2CTJ3` bootloader dumps (`sboot.bin`, `param-stock.bin`), combining `t810/`'s 9.7" `ANA38401` panel and `5870 mAh` battery layout with `t715/`'s Shannon LTE modem (`modem_v1`), `CM36652` ALS/prox, and `WM1814` AIF2 baseband audio. Physical first-boot verification on `SM-T815N0` hardware is pending.

## Before flashing anything

1. **Confirm your exact bootloader build.** These addresses and `calibrated_block.json` are strictly for **`SM-T815N0:KOR:OPEN:%d:T815N0KOS2CTJ3`** (`Oct 15 2020 11:38:12`). International `SM-T815` builds require re-profiling.
2. **Back up EFS, `m9kefs1-3`, `RADIO`, and full 8 MiB `PARAM`.** Never write `BOOTLOADER`, `EFS`, `RADIO`, `m9kefs1-3`, or `BOTA`. The loader writes `PARAM` (first `7,340,032` bytes only when built from retail `param-stock.bin`) and `CACHE` slots only.
3. **Confirm `t815.pit` partition offsets.** Ensure `PARAM` (`mmcblk0p8`) starts at sector `92160` and `CACHE` (`mmcblk0p20`) starts at sector `6553600` (200 MiB) on your unit before running `slot.py` or `t815-arm64-install`.
4. **Stop Shannon LTE modem services before test reboots.** `t815/loader/scripts/cycle.sh` enforces stopping `shannond.service` and `shannon-loader.service` before rebooting (CP boot programs eFuses).
5. **Extract stock `boot.img` DTB before enabling `modem_v1` or charging changes.** Verify `cp-shmem`/`cp-guard` reserved-memory, `cm36652@60` bus/GPIO wiring, `ana38401` GPIOs, and the 48-point NTC thermistor curve.
6. **Knox warranty bit** is permanently tripped by running custom kernels/loaders.

## Step-by-step path (Route 2: manual)

### 1. Read dumps from your tablet
```bash
dd if=/dev/mmcblk0boot0 of=/run/t815/userdata/media/0/sboot.bin bs=1M count=4
dd if=/dev/mmcblk0p8     of=/run/t815/userdata/media/0/PARAM-mmcblk0p8.bin bs=1M count=8
```
Place both in `t815/loader/dumps/` (never commit or share them).

### 2. Calibrate and build the `T8L1`/`T8LR` loader
```bash
cd t815/loader
python3 -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python -I scripts/sboot_calib.py calibrate
venv/bin/python -I scripts/build_kboot.py --prod --name kboot-t815 --verify
# Optional 2048x1536 landscape splash loader:
venv/bin/python -I scripts/build_kboot.py --prod --geometry wide \
    --art art/splash-bnuuy-and-me.png --luma-floor 4 --chroma-floor 3 \
    --name kboot-t815-splash --verify
venv/bin/python -I scripts/kboot_cases.py out/kboot-t815-logo.jpg --slot-good <slot.img>
```

### 3. Build kernel & install
- Apply `t815/kernel/patches/0001..0020` to the Linux 6.12 `omarchy-tab-s2-t815` tree (includes `0009` `modem_v1`, `0017` `cm36652`, `0018` `gts210_wm1814` with AIF2 baseband link, `0019` ASV fuse guard, and `0020` combined `gts210ltexx-hw.dtsi`).
- Keep `CONFIG_CM36652=m` (NOT `CS5032`). Leave `CONFIG_SEC_MODEM_V1=m` disabled until `cp-shmem`/`cp-guard` are confirmed from the stock DTB.
- Install using `t815/tools/t815-arm64-install`:
```bash
export ORIG_SHA=$(sha256sum dumps/PARAM-mmcblk0p8.bin | cut -c1-64)
export T815_TSSH=/path/to/omarchy-tab-s2-t815/device/tssh
T=../tools/t815-arm64-install

venv/bin/python -I scripts/slot.py backup CACHE-before.bin
venv/bin/python -I scripts/slot.py shrink
$T kernel Image DTB
$T rootfs omarchy-arm64 /path/to/rootfs-aarch64-omarchy45.img
$T modules omarchy-arm64 modules.tar.xz
$T loader out/kboot-t815-splash.param
$T status
```

### 4. Recovery & rescue
- Apply `t815/rescue/0001-the-loader-s-rescue.patch` to the rescue initramfs (`t815.paramrescue=1`).
- Fallback to stock: `$T unloader` (or flash your saved 8 MiB `PARAM-mmcblk0p8.bin` in download mode via Heimdall/Odin).
- On-device `T8L1` / `T8LR` magic guarantees neither `T715` (`T7K1`) nor `T810` (`T8K1`) slot images will be loaded accidentally.
