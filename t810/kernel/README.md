# The kernel side of the arm64 port (SM-T810 / gts210wifi)

What a Linux kernel needs to boot on the Galaxy Tab S2 9.7 Wi-Fi (SM-T810, `gts210wifi`) in
64 bits, started by the loader of [../](../README.md).

The tree is derived from [elkir0/omarchy-tab-s2](https://github.com/elkir0/omarchy-tab-s2) (Linux
v6.12.114 plus its ported patch series in [BruninTech/omarchy-tab-s2-t810](https://github.com/BruninTech/omarchy-tab-s2-t810)).
Because the SM-T810 is Wi-Fi-only (confirmed by the absence of any CP image in `T810XXS2DTK2`),
upstream patch `0009` (`modem_v1`) has been removed completely.

> **Verification status:** Patch `0017` (`cs5032`) and all `gts210wifi` device-tree updates were
> derived from the `T810XXS2DTK2` stock DTB, `t810.pit`, and the LineageOS 18.1
> kernel image (`cs5032` driver disassembly + Unicorn verification), and offline tooling checks pass.
> Full kernel compilation and first-boot execution on the physical SM-T810 hardware remain pending.

## The patches

| Patch | What it does |
|---|---|
| `0001` | **arm64: exynos5433: MCT without the architected timer.** The ARM generic counter does not run on this boot path: `CNTFRQ_EL0` reads 0. arm64 Linux panics on that, and its delays count the counter. For a machine compatible with `samsung,exynos5433` there is no panic, and no calibration from the counter, when the rate is 0; `__delay()` counts loop iterations. The Exynos MCT keeps time. |
| `0002` | **arm64: exynos5433: start the secondary CPUs without PSCI.** The enable-method `samsung,exynos5433-el2`, under `CONFIG_ARM64_EXYNOS5433_SMP`. The entry is a twelve-word AArch32 stub whose only job is the monitor call the loader makes for the boot CPU, `SMC 0x82000400`, which switches the core to AArch64 at EL2. An AArch64 stub `eret`s to EL1, and a holding pen hands the core to `secondary_entry()` once its own MPIDR is there. The CPU side is the 32-bit kernel's sequence, register for register. |
| `0003` | **dt-bindings: arm: cpus: the enable-method `samsung,exynos5433-el2`.** |
| `0004` | **arm64: dts: exynos: gts210wifi: the board for a 64-bit kernel.** The 64-bit board file includes the 32-bit `exynos5433-gts210wifi.dts` and gives the eight CPU nodes the enable-method. |
| `0005` | **arm64: exynos5433: fix the MPIDR check of the secondary CPUs.** A shift of 6 bits where the code meant affinity level 2 refused every A53 secondary. |
| `0006` | **arm64: topology: no warning without an architected timer.** These cores have no AMU, so nothing is lost when the timer's rate reads 0. |
| `0007` | **arm64: dts: exynos: gts210wifi: the A57 at 1.2 GHz at most (stage 1).** The A57 levels above 1.2 GHz are left out of `cluster_a57_t810_opp_table` until stage 2 has run on arm64. BUCK2 is capped at 1.0625 V (widened to 1.075 V in `0019`), and the A57 cooling states are renumbered. |
| `0008` | **arm64: dts: exynos: gts210wifi: no System MMU for a 64-bit kernel.** Disables the twelve System MMUs so DECON and media masters probe immediately without `OF_IOMMU` deferred-probe timeouts. |
| `0010` | **arm64: exynos5433: CPU hot-unplug and suspend to RAM without PSCI.** |
| `0011` | **arm64: exynos5433: cpuidle C2 per core without PSCI.** |
| `0012` | **arm64: dts: exynos: gts210wifi: the energy model, for EAS.** Carries the SM-T715 Exynos 5433 coefficients (177 for A53, 648 for A57) as initial values pending physical SM-T810 power measurements. |
| `0013` | **extcon: sm5502: VBUSIN to VBUSOUT for a USB OTG cable.** |
| `0014` | **power: supply: sm5703: USB OTG boost for a USB host cable.** |
| `0015` | **arm64: dts: exynos: gts210wifi: USB host through an OTG adapter.** Sets `dr_mode = "otg"` and `extcon = <&muic>` on `dwc3`. |
| `0016` | **arm64: dts: exynos: gts210wifi: feed the MFC from ACLK_MFC_400.** |
| `0017` | **iio: light: cs5032: a driver for the Dyna Image CS5032 on gts210wifi.** Replaces SM-T715's `cm36652` with the Dyna Image CS5032 RGB+IR sensor at `0x1c` on `hsi2c_10` (`0x14de0000`), verified from `T810XXS2DTK2` DTB and LineageOS 18.1 kernel disassembly/Unicorn emulation. |
| `0018` | **ASoC: samsung: gts210_wm1814: detect the headphones and the headset.** Headset/HP jack detection for `gts210_wm1814.c` with all cellular modem AIF2 DAI and controls stripped. |
| `0019` | **soc: samsung: exynos5433: a guard on the chip's ASV fuses.** Reads `0x10004000` (`asv-fuses@10004000`) and fails closed into safe mode (1.2 GHz CPU, 160 MHz GPU at boot voltages) for any chip not matching the validated profile — protective on unprofiled SM-T810 chips on first boot. |

Patches `0001` to `0003`, `0005`, `0006` and `0010` are for any Exynos 5433 started this way.
`0010` touches only `arch/arm64/kernel/`, with its entry in `arch/arm64/Kconfig` and its line in the
Makefile: no board file, no driver. Like `0002`, it relies on this tablet's secure monitor: another
device's monitor should be read first ([../docs/SMP-MONITOR.md](../docs/SMP-MONITOR.md)). Patches
`0004`, `0007`, and `0008` change board/DTS files that exist in `omarchy-tab-s2-t810`; upstream
patch `0009` (`modem_v1`) is removed completely because `SM-T810` is Wi-Fi-only.

The findings behind them are in [../docs/FINDINGS.md](../docs/FINDINGS.md), sections 13, 14, 17, 19
and 23. The comments of `0010` cite the monitor's reading as `docs/arm64-monitor-smc.md` of the
port: it is [../docs/SMP-MONITOR.md](../docs/SMP-MONITOR.md) here.

## What the kernel must be

| Need | Why |
|---|---|
| `CONFIG_CLKSRC_EXYNOS_MCT=y` | the time base: the architected timer does not run |
| `CONFIG_ARM64_EXYNOS5433_SMP=y` | the seven other cores |
| `CONFIG_ARM64_EXYNOS5433_SUSPEND=y` | suspend to RAM without PSCI (`0010`). It needs `ARM64_EXYNOS5433_SMP`, `SUSPEND`, `HOTPLUG_CPU` and `CPU_PM`, and registers nothing unless the command line has `exynos5433_sleep=on` or `=dryrun` |
| `CONFIG_COMPAT=y` | 32-bit user space. Waydroid's arm64 Android image runs 32-bit services (`boringssl_self_test32`, `zygote64_32`) and 32-bit apps. Off until 2.1.0; the build's check no longer requires it off |
| `CONFIG_SAMSUNG_SEC_LOG_CONSOLE=y` | `console=sec_log`: the kernel's log goes on in S-Boot's RAM log ring, where the loader's ledger reads `KBOOT: up`. Without that mark the ledger counts every boot as a failed try, and the tablet never boots arm64 twice in a row |
| `CONFIG_S3C2410_WATCHDOG=y` | the loader arms the watchdog; the kernel must neither stop it nor let it fire |
| The initramfs built in | the loader passes no initrd: the kernel's own initramfs mounts the root |
| `CONFIG_RANDOMIZE_BASE` not set | the kernel of this port is built without it: the loader starts the `Image` at a fixed address, 0x42000000. A kernel with it has not been tried |
| An uncompressed `Image`, with a text offset of 0 | a slot of CACHE holds it as it is: no compression, no decompressor in the loader |

## The boot arguments the loader depends on

The daily arguments of the tablet are in `config/bootargs-daily.dts` (in the fork). Four of them
matter to the loader:

| Argument | Why |
|---|---|
| `console=sec_log sec_log=0x200000@0x26000000` | the kernel's log goes on in the ring, so that `KBOOT: up` reaches the ledger |
| `s3c2410_wdt.tmr_atboot=1` | without it the driver stops, at probe, the watchdog the loader armed |
| `watchdog.handle_boot_enabled=1 watchdog.open_timeout=120` | the kernel's watchdog core feeds the watchdog the loader armed, for 120 s at most after boot, until a service of the system opens it |
| `quiet` | console loglevel 4: the boot mark, at level 3, still reaches the ring |

A test image, which resets by itself, uses `watchdog.handle_boot_enabled=0` instead: there the
kernel must not feed the watchdog at all.

Since 2.1.0 the daily arguments also carry `exynos5433_sleep=dryrun`, for the kernel rather than
the loader: the system sleep is registered, and a sleep is real only once armed
(`/sys/module/exynos5433_sleep/parameters/arm`, for one sleep). and its `t810-sleep` arms it after powering the Wi-Fi/Bluetooth chip down (the SM-T810 has no cellular modem); a suspend that nothing prepared stays a dry run.

Since patches `0011` and `0012`, three more:

- `cpuidle_exynos5433.enable=1`: C2 per core from boot;
- `smp_exynos5433.hotplug=1`: the A57 hot-unplug, which the image's `t810-keys` uses while the screen is dark;
- `workqueue.power_efficient=1`.

The configuration adds `CONFIG_CPU_IDLE`, `CONFIG_CPU_IDLE_GOV_MENU`,
`CONFIG_ARM64_EXYNOS5433_CPUIDLE`, `CONFIG_ENERGY_MODEL`, `CONFIG_CS5032=m`,
`CONFIG_USB_DWC3_DUAL_ROLE` (with `CONFIG_USB_DWC3_GADGET=n`), `CONFIG_USB_XHCI_HCD`,
`CONFIG_USB_XHCI_PLATFORM`, `CONFIG_V4L_MEM2MEM_DRIVERS=y`, `CONFIG_VIDEO_SAMSUNG_S5P_MFC=m`, and
`CONFIG_EXT4_FS_SECURITY=y`.

## Building & Current Status

In the fork: `../build-arm64.sh` builds the kernel in a container from a clone of that tree, with
`config/` and the boot argument overlays, writing `Image`, modules, and `gts210wifi-*.dtb`.
All SM-T715 empirical results summarized from upstream apply to the shared Exynos 5433 SoC and
remain to be validated on physical SM-T810 (`gts210wifi`) hardware at first boot.
