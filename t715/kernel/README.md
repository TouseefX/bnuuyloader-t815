# The kernel side of the arm64 port

What a Linux kernel needs to boot on the Galaxy Tab S2 8.0 (SM-T715) in 64 bits, started by the
loader of [../](../README.md).

The tree is the kernel tree of [omarchy-tab-s2](https://github.com/elkir0/omarchy-tab-s2): Linux
v6.12.114 plus its patch series, on the branch of its 1.0.5 release. The patches of `patches/` go
on top of it, in their order, with `git am`. The kernel of omarchy-tab-s2 2.1.0 (2026-11-26) is
`6.12.114-00106-gd30e37ad41ab`: that tree with the first ten patches, built with the
configuration of `config/` (in the fork) as it was then. `0011` and `0012` (2026-11-27) are in
omarchy-tab-s2 2.2.0, kernel `6.12.114-00108-gc93ed45fae21`. `0013` to `0015` (2026-11-28) are in
omarchy-tab-s2 2.3.0, kernel `6.12.114-00111-gf7ecf369ac08`. `0016` to `0019` (2026-11-28) are in
omarchy-tab-s2 2.4.0, kernel `6.12.114-00115-g4c339c7f28b8`, built with the configuration of
`config/` as it is now.

## The patches

| Patch | What it does |
|---|---|
| `0001` | **arm64: exynos5433: MCT without the architected timer.** The ARM generic counter does not run on this boot path: `CNTFRQ_EL0` reads 0. arm64 Linux panics on that, and its delays count the counter. For a machine compatible with `samsung,exynos5433` there is no panic, and no calibration from the counter, when the rate is 0; `__delay()` counts loop iterations. The Exynos MCT keeps time. |
| `0002` | **arm64: exynos5433: start the secondary CPUs without PSCI.** The enable-method `samsung,exynos5433-el2`, under `CONFIG_ARM64_EXYNOS5433_SMP`. The entry is a twelve-word AArch32 stub whose only job is the monitor call the loader makes for the boot CPU, `SMC 0x82000400`, which switches the core to AArch64 at EL2. An AArch64 stub `eret`s to EL1, and a holding pen hands the core to `secondary_entry()` once its own MPIDR is there. The CPU side is the 32-bit kernel's sequence, register for register. |
| `0003` | **dt-bindings: arm: cpus: the enable-method `samsung,exynos5433-el2`.** |
| `0004` | **arm64: dts: exynos: gts28ltexx: the board for a 64-bit kernel.** The 64-bit board file includes the 32-bit one and gives the eight CPU nodes the enable-method. |
| `0005` | **arm64: exynos5433: fix the MPIDR check of the secondary CPUs.** A shift of 6 bits where the code meant affinity level 2 refused every A53 secondary. |
| `0006` | **arm64: topology: no warning without an architected timer.** These cores have no AMU, so nothing is lost when the timer's rate reads 0. |
| `0007` | **arm64: dts: exynos: gts28ltexx: the A57 at 1.2 GHz at most (stage 1).** The A57 levels above 1.2 GHz are left out of the board's table until stage 2 of the frequency plan has run on arm64. BUCK2 is capped at 1.0625 V, the A57 cooling states are renumbered. |
| `0008` | **arm64: dts: exynos: gts28ltexx: no System MMU for a 64-bit kernel.** On arm64 the kernel selects `OF_IOMMU`. With no System MMU driver built, DECON and three other masters waited for the deferred-probe timeout, 16.9 s into the boot: a black screen behind the bootloader's logo. The twelve System MMUs are disabled; DECON binds at 0.5 s. |
| `0009` | **misc: modem_v1: build on arm64.** The driver has no 32-bit-only code; a Kconfig dependency and a `sizeof(size_t) == 4` assertion kept it to ARM. |
| `0010` | **arm64: exynos5433: CPU hot-unplug and suspend to RAM without PSCI.** Hot-unplug is the 32-bit kernel's `exynos5433_cpu_die()`, from AArch64 EL1: the HOTPLUG boot flag, the core's power off in the PMU, then the monitor's SHUTDOWN call; a core powered back on comes in again through the AArch32 stub of `0002`, and `cpu_kill` polls the PMU status. By hand it stays refused until `/sys/module/smp_exynos5433/parameters/hotplug` is 1; a system sleep may. Suspend to RAM (`CONFIG_ARM64_EXYNOS5433_SUSPEND`): the 32-bit kernel's PMU and clock programming, unchanged; the monitor's SLEEP call, from AArch64, inside `cpu_suspend()`; and the way back through a second twelve-word AArch32 stub, `exynos5433_resume_entry`, which the firmware jumps to on a wake-up: `SMC 0x82000400` again, EL2 set up as for a secondary, `eret` to `cpu_resume` at EL1. `exynos5433_sleep=on` or `=dryrun` and the one-shot arm switch work as on 32 bits. `c2test` powers one secondary down and back through the resume stub while the system runs. |
| `0011` | **arm64: exynos5433: cpuidle C2 per core without PSCI.** The vendor kernel's per-core power-down as an idle state. `exynos5433_c2_suspend()` writes the resume address, the DIRECTGO magic and the core's C2 flag, then calls the monitor's SAVE and SHUTDOWN inside `cpu_suspend()`. `drivers/cpuidle/cpuidle-exynos5433.c` (`CONFIG_ARM64_EXYNOS5433_CPUIDLE`) has three drivers: CPU0 WFI only, the A53s and the A57s WFI and C2. They are entered with `CPU_PM_CPU_IDLE_ENTER_PARAM_RCU`, as cpuidle-psci does. Nothing is registered without `cpuidle_exynos5433.enable=1`. The secondaries' boot poll also counts a core's arrival as powered: a core brought online could reach C2 before the poll read the PMU. `c2wake` tests a core's wake-up by itself ([../docs/CPUIDLE.md](../docs/CPUIDLE.md)). |
| `0012` | **arm64: dts: exynos: gts28ltexx: the energy model, for EAS.** Each CPU node's `dynamic-power-coefficient`, measured on the tablet: 177 for the A53s, 648 for the A57s. With `CONFIG_ENERGY_MODEL` the scheduler runs energy-aware ([../docs/ENERGY-MODEL.md](../docs/ENERGY-MODEL.md)). |
| `0013` | **extcon: sm5502: VBUSIN to VBUSOUT for a USB OTG cable.** For an OTG cable the driver routed D+/D- to USB but left the VBUSIN switch open; on the SM5703 the charger's 5 V boost comes out on VBUSOUT and reaches the connector only through that switch. MANUAL_SW1 (0x13) = 0x25, as Samsung's own SM5703 MUIC driver writes it: D+/D- to USB, VBUSIN to VBUSOUT. A detach opens both switches, as before ([../docs/USB-OTG.md](../docs/USB-OTG.md)). |
| `0014` | **power: supply: sm5703: USB OTG boost for a USB host cable.** On `EXTCON_USB_HOST` the charger puts the chip in USB OTG mode, in Samsung's sequence: OTGCURRENTCNTL (0x60) bits 1:0 = 3 (1200 mA), FLEDCNTL6 (0x19) BSTOUT = 0x0A (5.0 V), CNTL (0x0C) mode = 7; cable gone, BSTOUT = 0x05 (4.5 V) and mode 5. STATUS1 (0x08) bit 7 OTGFAIL turns the boost off until the next plug. INT1-4 and INTMSK1-4 stay out of the regmap ([../docs/USB-OTG.md](../docs/USB-OTG.md)). |
| `0015` | **arm64: dts: exynos: gts28ltexx: USB host through an OTG adapter.** The 64-bit-only `exynos5433-gts28ltexx-otg.dtsi` sets `dr_mode = "otg"` and `extcon = <&muic>` on dwc3: an OTG adapter (`EXTCON_USB_HOST`) makes the DRD controller a host through xHCI, anything else a device. The 32-bit board file keeps the port a device only ([../docs/USB-OTG.md](../docs/USB-OTG.md)). |
| `0016` | **arm64: dts: exynos: gts28ltexx: feed the MFC from ACLK_MFC_400.** The SoC's MFC v8 node is complete and enabled, but the board has to set CMU_MFC's input mux to `ACLK_MFC_400`, or it can stay on the oscillator; the 64-bit-only `exynos5433-gts28ltexx-mfc.dtsi` does it. With `CONFIG_VIDEO_SAMSUNG_S5P_MFC=m` (and `CONFIG_V4L_MEM2MEM_DRIVERS=y`) and the firmware in the root, s5p-mfc registers a decoder and an encoder: on the SM-T715 (2026-11-28) a 1080p30 H.264 clip decoded at 150 fps for 0.54 s of CPU, against 135 fps for 8.00 s in software. |
| `0017` | **iio: light: cm36652: a driver for the Capella CM36652, and the Tab S2's sensor.** A new IIO driver for the light half of the CM36652 (red, green, blue and white counts, a shared integration time, an illuminance from the green channel); the proximity half is put in shutdown at probe and resume, so its IR LED never runs. The binding is `capella,cm36652.yaml`; the 64-bit-only `exynos5433-gts28ltexx-als.dtsi` puts the sensor on the board's bit-banged bus (gpd4-1 SDA, gpd4-2 SCL). The integration time field is two bits (40, 80, 160 and 320 ms), measured: under steady light the counts doubled at each step. The lux scale is an approximation (the CM3323's published sensitivity, behind the cover glass). On the SM-T715 (2026-11-28) the driver probes and the image's automatic brightness follows it. |
| `0018` | **ASoC: samsung: gts28_wm1814: detect the headphones and the headset.** The machine driver never gave the WM1814 a jack, so arizona-jack stayed idle; `late_probe` now creates a "Headset" jack with the HP and Headset Mic pins and the four MICD buttons as `BTN_0` to `BTN_3`, and hands it to the codec with `snd_soc_component_set_jack()`. The card's controls are "HP Jack" and "Headset Mic Jack"; the headset microphone gets its widget and route (MICBIAS1 to IN2B). On the SM-T715 (2026-11-28) the card registers with both controls off when nothing is plugged, and a headset plugged in turns "HP Jack" on: with omarchy-tab-s2's UCM, the sound moves from the speaker to the headphones and back. The headset's microphone was not tried. |
| `0019` | **soc: samsung: exynos5433: a guard on the chip's ASV fuses.** The board's CPU and GPU voltages are those of one chip (ASV table version 8, group 1); another chip may need more. `exynos5433-atlas-asv` reads the five ASV fuse words at `0x10004000` (a new `samsung,exynos5433-asv-fuses` node) at `core_initcall`, before cpufreq-dt's device is made. On the reference values nothing changes; otherwise, or with `exynos5433_asv.safe=1`, it removes `operating-points-v2` from the eight CPU nodes and the GPU node, and neither it nor `exynos5433-g3d-abb` writes a body bias or an EMA: the clusters stay at the bootloader's 1.2 GHz on the chip's own voltages, the GPU at 160 MHz. BUCK2's and BUCK3's ranges are widened (900 to 1175 mV, 875 to 1175 mV) so that regulator probe changes no chip's boot voltage, and stage 1 caps BUCK2 at 1.075 V. A host test checks the decision (200,417 cases). The design is [ASV-STUDY.md](../docs/ASV-STUDY.md). On the SM-T715 (2026-11-28): reference values, everything as before; with `exynos5433_asv.safe=1`, no cpufreq or GPU devfreq, 1.2 GHz at 1.0625 V and 1.1625 V. |

Patches `0001` to `0003`, `0005`, `0006` and `0010` are for any Exynos 5433 started this way.
`0010` touches only `arch/arm64/kernel/`, with its entry in `arch/arm64/Kconfig` and its line in the
Makefile: no board file, no driver. Like `0002`, it relies on this tablet's secure monitor: another
device's monitor should be read first ([../docs/SMP-MONITOR.md](../docs/SMP-MONITOR.md)). Patches
`0004`, `0007`, `0008` and `0009` change files that exist only in the tree of omarchy-tab-s2: the
board file of this tablet and the modem driver it imports.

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
(`/sys/module/exynos5433_sleep/parameters/arm`, for one sleep). The root's `t715-sleep` arms it
after it has powered the modem's CP and the Wi-Fi/Bluetooth chip down; a suspend that nothing
prepared stays a dry run. With the Wi-Fi chip left up, the first real sleep never resumed: the
board reset.

Since 2026-11-27 (patches `0011` and `0012`, in omarchy-tab-s2 2.2.0), three more:

- `cpuidle_exynos5433.enable=1`: C2 per core from boot;
- `smp_exynos5433.hotplug=1`: the A57 hot-unplug, which the image's `t715-keys` uses while the
  screen is dark;
- `workqueue.power_efficient=1`.

The configuration adds `CONFIG_CPU_IDLE`, `CONFIG_CPU_IDLE_GOV_MENU`,
`CONFIG_ARM64_EXYNOS5433_CPUIDLE` and `CONFIG_ENERGY_MODEL`. Since 2026-11-28 (patches `0013` to
`0015`, in omarchy-tab-s2 2.3.0) it also adds `CONFIG_USB_DWC3_DUAL_ROLE` (with `CONFIG_USB_DWC3_GADGET=n`:
the choice ends with dual role), `CONFIG_USB_XHCI_HCD`, `CONFIG_USB_XHCI_PLATFORM` and
`CONFIG_SCSI=y`, and as modules the class drivers a USB host needs: SCSI disks, usb-storage, UAS,
NTFS3, HID multitouch, Logitech and Apple HID, usbnet with CDC Ethernet, CDC NCM and RNDIS host,
AX88179 and RTL8152, USB audio, CDC ACM, USB serial (FTDI, CP210x, CH341, PL2303), UVC. Since
2026-11-28 (patches `0016` to `0018`, in omarchy-tab-s2 2.4.0) it also adds `CONFIG_V4L_MEM2MEM_DRIVERS=y`
and `CONFIG_VIDEO_SAMSUNG_S5P_MFC=m` (the MFC, `0016`), `CONFIG_CM36652=m` (the ambient light
sensor, `0017`) and `CONFIG_EXT4_FS_SECURITY=y` (security.* extended attributes on ext4, so the
root keeps file capabilities; the 32-bit release builds without them). The build's
configuration check accepts a symbol the 32-bit release builds and our own lines change on
purpose (`CONFIG_X=n` included): `CONFIG_USB_DWC3_GADGET`.

## Building

In the fork: `../build-arm64.sh` builds the kernel in a container from a clone of that tree, with
`config/` and the boot argument overlays, and writes the `Image`, the modules and the device trees
(`gts28ltexx-daily.dtb` among them: the device tree of a release). The test kernel of the first
boots, with a static init that reads the tablet's state and restarts it, is in `test-kernel/` (in
the fork).

### Rebuilding the kernel of a release

The release string of the latest published kernel is in `config/kernel.release`: `6.12.114-`, the
number of patches over Linux 6.12.114, then the hash of the last patch in the tree it was committed
in.
That tree is not published, and `git am` gives every patch a new hash, so a clone of the published
patches gives another release string; made on a case-insensitive volume (the usual one on macOS),
it also ends in `-dirty`. When `T715_KERNEL_RELEASE` names that file, the script gives the kernel
the published string and counts as modified only what is modified besides the 13 paths such a
volume cannot keep:

```bash
T715_KERNEL_RELEASE="$PWD/kernel/config/kernel.release" T715_ARM64_VOLUME=t715-kbuild-arm64-repro \
    bash build-arm64.sh --clean
```

It refuses a string whose number of patches is not the clone's, and a modified tree.

Three inputs are not made by the script:

- `kernel-out/initramfs-root`: `out/initramfs/root` of omarchy-tab-s2's
  `arm64/rootfs/initramfs/build-initramfs.sh`, at the release's tag, copied as it is (`cp -a`).
  The kernels of 2.1.0 to 2.3.0 are an exception: their `init` had a bring-up shell over USB
  added (`t715.usbshell=1`, telnet as root with no password) and four lines of comment of a tree
  that is not published. That `init` is not published, so those three Images cannot be rebuilt
  byte for byte; the shell is not in any later kernel.
- the Docker image `t715-kbuild`: `omarchy-tab-s2`'s `kernel/docker/kbuild.Dockerfile`. It is
  `debian:trixie` with the packages of the day; a build on 2026-11-28 gave the image of 2026-11-27
  package for package (gcc 14.2.0-19, binutils 2.44-3).
- the identity: the script's defaults (`#1 t715-arm64@port`, `Sat Nov 21 12:00:00 UTC 2026`).

With these, the `Image`, the device trees and the modules are the release's, byte for byte. For
2.4.0 this was checked on 2026-11-29 from public sources alone: fresh clones of omarchy-tab-s2
(at `ffc6a7f`) and of this fork (at `a0358d5`) from GitHub, Linux `v6.12.114` from kernel.org,
the 96 patches of the 1.0.5 series then `0001` to `0019` (115 commits), the initramfs of
`build-initramfs.sh` as it is, and `T715_KERNEL_RELEASE` naming `6.12.114-00115-g4c339c7f28b8`:
the `Image`, `gts28ltexx-daily.dtb`, `gts28ltexx-base.dtb` and the 112 modules were those of the
release's build. For 2.3.0 it was checked on 2026-11-28 against `usr/lib/t715-golden/kernel.slot`
of `omarchy-arm64.img`, but only with that release's own `init` (not published).

The loader checks what it is given: the arm64 magic of the `Image`, a text offset of 0, the
`image_size` of its header (the kernel's footprint in memory, `.bss` included), and the magic and
the `totalsize` of the device tree.

## State on 2026-11-26

**Proven on the tablet.** The ten patches, on Linux 6.12.114: one core first, then the eight cores
under load (2026-11-24), then the full kernel of the daily system, at every boot since 2026-11-25.
`0010` on 2026-11-26: CPU7, then the whole A57 cluster, then all seven secondaries down to CPU0
alone and back, four rounds, no error; `c2test` on CPU1 (down in 73 us, back 81 us after
power-on); five real sleeps out of five woke, with the modem's CP and the Wi-Fi/Bluetooth chip
powered down first: four on the PMIC's RTC alarm, one on the power key after 165 s on battery,
through the root's `t715-sleep` ([../docs/FINDINGS.md](../docs/FINDINGS.md), section 23).

**Built or rehearsed only.** Nothing: every patch has run.

**Open.** A sleep with the Wi-Fi chip left powered (the first try reset the board). The power the
tablet draws asleep. A secondary's power-down as an idle state: `c2test` shows the way back, no
cpuidle driver uses it. The A57 above 1.2 GHz. Another kernel version.
