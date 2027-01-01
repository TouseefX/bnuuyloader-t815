<p align="center"><img src="https://github.com/meowybnuuy/bnuuyloader/blob/main/bnuuy.gif?raw=true" width="128" height="128"></p>
<h1 align="center">bnuuyloader for the Galaxy Tab S2</h1>

<p align="center"><strong>Run 64-bit Linux on the Samsung Galaxy Tab S2 9.7 Wi-Fi (SM-T810 / gts210wifi).</strong><br>
The adaptation of <a href="https://github.com/meowybnuuy/bnuuyloader">bnuuyloader</a> and <a href="https://github.com/elkir0/bnuuyloader">elkir0/bnuuyloader</a> (`t715/`) to the SM-T810.</p>

The Galaxy Tab S2 has an Exynos 5433: a 64-bit SoC that Samsung's signed bootloader only starts in
32 bits. [bnuuyloader](https://github.com/meowybnuuy/bnuuyloader), by **bnuuy**, found the way in,
on a Galaxy Note 4: a vulnerability in the boot logo, CVE-2026-21155, lets code run inside the
bootloader, early enough to switch the SoC to 64 bits and start a kernel of one's own.

**This fork (`BruninTech/bnuuyloader-t810`) ports [elkir0/bnuuyloader](https://github.com/elkir0/bnuuyloader)'s Galaxy Tab S2 8.0 LTE (`t715/`) work to the Wi-Fi-only Galaxy Tab S2 9.7 (`SM-T810` / `gts210wifi`, bootloader `T810XXS2DTK2`) under [`t810/`](t810/), keeping upstream `t715/` intact as reference.** On top of upstream's entry principle and monitor call, it provides the T810 production loader (`kboot-t810` / `kboot-t810-splash`), 2048x1536 splash tooling, rescue patch for `BOOT`/`RECOVERY`, and 6.12 kernel patch series (with `ANA38401` 9.7" panel, `CS5032` light sensor, Wi-Fi-only `WM1814` audio routing, and 5870 mAh battery/48-point thermistor tables). Loader images are built and verified in Unicorn against `T810XXS2DTK2` `sboot.bin`; physical first-boot testing on the target `SM-T810` hardware is still pending.

It is not affiliated with bnuuy, elkir0, Samsung, or Omarchy.

> **Disclaimer:** This `SM-T810` (`gts210wifi`) port was fully AI-made (with Gemini 4 Neon inside Google Antigravity). Flash and test at your own risk — BruninTech is not responsible if it bricks your device.
>
> ```c
> /*
>  * Your warranty is now void.
>  *
>  * I am not responsible for bricked devices, dead SD cards,
>  * thermonuclear war, or you getting fired because the alarm app failed. Please
>  * do some research if you have any concerns about features included in this ROM
>  * before flashing it! YOU are choosing to make these modifications, and if
>  * you point the finger at me for messing up your device, I will laugh at you.
>  */
> ```

<p align="center"><img src="t810/loader/art/splash-preview.png" width="230" alt="The boot screen: a white rabbit and a pale butterfly, centred on a black background"></p>

*The boot screen. The tablet's own bootloader draws it before any kernel runs: the forged boot
logo covers the whole panel. The picture is the owner's.*

## What this fork is

| | |
|---|---|
| **A port of bnuuyloader to SM-T810** | the Galaxy Tab S2 9.7 Wi-Fi (`SM-T810` / `gts210wifi`), bootloader `T810XXS2DTK2` (ported from elkir0's `SM-T715` `T715XXU2CRH1` implementation under `t715/`). No cellular modem exists on this Wi-Fi-only SKU. |
| **A loader for every boot** | it lives in the `PARAM` partition (`7 MiB` extent inside `8 MiB` `mmcblk0p8`). It starts a 64-bit kernel from a slot of the `CACHE` partition (`T8K1` magic), checks what it starts, and hands back to S-Boot whenever it has nothing to start. |
| **A boot screen** | the forged logo covers the full `2048x1536` landscape framebuffer. |
| **A way back** | a failed attempt costs the next two boots; a lost loader is put back by the rescue in `BOOT`/`RECOVERY`, by itself. |
| **A whole port, told** | the `t810/` loader, kernel patch series, tools, and porting/findings docs derived from `T810XXS2DTK2`, `t810.pit`, and LineageOS 18.1. |
| **A turnkey install** | installer flow via [omarchy-tab-s2-t810](https://github.com/BruninTech/omarchy-tab-s2-t810) `boot/golden/` checks `T810XXS2DTK2` `PARAM` SHA-256 and builds `kboot-t810-splash` on-device ([t810/docs/GO-ARM64.md](t810/docs/GO-ARM64.md), section 1). |

None of it would exist without bnuuy's work. The idea of entering through the boot logo, the
principle of the entry, and the monitor call that makes 64 bits possible are bnuuyloader's:
[How this fork goes beyond upstream](#how-this-fork-goes-beyond-upstream) says what was kept and
what was added, and [CREDITS.md](CREDITS.md) who made what.

## What you get

| Part | What it does | Where |
|---|---|---|
| **The loader (`t810/`)** | runs inside S-Boot `T810XXS2DTK2` at every boot, reads a kernel through S-Boot's storage reader (`0x0206ba78`), checks its hashes, and starts it in 64 bits with all eight cores | `t810/loader/`; [t810/README.md](t810/README.md) |
| **The boot screen** | a picture on the whole `2048x1536` panel, drawn by S-Boot itself, and the tool that makes a logo from any picture | `t810/loader/art/`; [t810/docs/SPLASH.md](t810/docs/SPLASH.md) |
| **The rescue** | a small system for `BOOT` and `RECOVERY` that restores a working `PARAM` loader when `PARAM` holds none | `t810/rescue/`; [t810/docs/RESCUE.md](t810/docs/RESCUE.md) |
| **The kernel, in 64 bits** | eighteen `SM-T810` patches on Linux 6.12.114 (MCT time base, non-PSCI SMP + hotplug/suspend, `gts210wifi` DT with `ANA38401` 2048x1536 panel, Wi-Fi-only `WM1814` audio + jack detection, `CS5032` light sensor, cpuidle/EM, USB OTG host, MFC clock, ASV guard); configuration and build | `t810/kernel/`; `t810/build-arm64.sh` |
| **The Omarchy image** | in the sibling fork [omarchy-tab-s2-t810](https://github.com/BruninTech/omarchy-tab-s2-t810), under [arm64/](https://github.com/BruninTech/omarchy-tab-s2-t810/tree/main/arm64) (ported from [elkir0/omarchy-tab-s2](https://github.com/elkir0/omarchy-tab-s2)) | [omarchy-tab-s2-t810 arm64/](https://github.com/BruninTech/omarchy-tab-s2-t810/tree/main/arm64) |
| **The tools** | installer helpers (`t810-arm64-install`), `PARAM` builder, Unicorn case runner, ring readers (`seclog_dump`) | `t810/tools/`; `t810/loader/scripts/` |
| **The documentation** | S-Boot addresses, `SM-T715` vs `SM-T810` hardware diffs, porting plan, findings, rescue, kernel configuration, roadmap | `t810/docs/` |
| **A guide in two routes** | the short route (download/install) and the long route for power users | [t810/docs/GO-ARM64.md](t810/docs/GO-ARM64.md) |

## Verification status (`SM-T810`)

- **Build & emulator verified:** `build_kboot.py --prod --verify` passes for both `kboot-t810.param` and `kboot-t810-splash.param` against `T810XXS2DTK2` `sboot.bin` and `param.bin`; `kboot_cases.py` passes **27/27** scenarios in Unicorn; `decode_and_draw` verifies the `2048x1536` landscape splash framebuffer; `cs5032` lux math verified against vendor coefficients.
- **Awaiting physical first boot on SM-T810:** On-device execution of `kboot-t810` on physical `T810XXS2DTK2` hardware, Linux 6.12 `SM-T810` kernel boot, 8-core SMP, sleep/resume, USB OTG, MFC, `CS5032` I2C probe, and `WM1814` audio jack detection have not yet been run on the target tablet. Upstream's `t715/` reference column below summarizes elkir0's tested `SM-T715` hardware baseline (`T715XXU2CRH1`).

<details>
<summary>Upstream SM-T715 (t715/) hardware-tested baseline by elkir0 (kept intact in t715/)</summary>

| What | State on upstream SM-T715 (`T715XXU2CRH1`, rev 9) |
|---|---|
| ARM32 code inside S-Boot, from a forged boot logo | works, and hands control back to S-Boot |
| AArch64 at EL2, through the same monitor call as upstream | works, on the boot core and on the others |
| The production loader, in PARAM for good | `kboot7`: ran at every boot since 2026-11-25 (`t715/`) |
| Suspend, cpuidle, EM, USB OTG, MFC, ASV guard, rescue | tested on elkir0's physical SM-T715 unit (`t715/docs/FINDINGS.md`) |

</details>

What was found for `SM-T810` (`T810XXS2DTK2`) vs `SM-T715` is written up in
[`t810/docs/FINDINGS.md`](t810/docs/FINDINGS.md) and [`t810/docs/PORTING-PLAN.md`](t810/docs/PORTING-PLAN.md). How the loader works and how to work with it:
[`t810/README.md`](t810/README.md). How to install arm64 on a tablet in order:
[`t810/docs/GO-ARM64.md`](t810/docs/GO-ARM64.md).

## Two ways to use it

- **The short route:** [omarchy-tab-s2-t810](https://github.com/BruninTech/omarchy-tab-s2-t810)'s installer checks the tablet's `PARAM` against `boot/golden/`, builds `kboot-t810-splash` on-device from the stock `PARAM`, and verifies its SHA-256 before writing (`PARAM` extent `7340032` bytes). See [t810/docs/GO-ARM64.md](t810/docs/GO-ARM64.md), section 1.
- **The long route, for power users:** Dump your tablet's `sboot.bin` and `param.bin`, build `t810/loader/`, rehearse with `kboot_cases.py`, build the `t810/kernel/` tree, and install with a rescue path in place (`BOOT`/`RECOVERY`). See [t810/docs/GO-ARM64.md](t810/docs/GO-ARM64.md), section 2.

## What you must provide yourself

Two files from **your own** `SM-T810` (`T810XXS2DTK2`), which no script commits and which must never be committed or shared: `sboot.bin` and `param.bin`. Put them in `t810/loader/dumps/`: see "What you need" in [`t810/README.md`](t810/README.md).

## Before you touch a tablet

**Own device only.** This is a bootloader exploit. It writes the PARAM partition. Know how to put a
stock PARAM back before you write one.

What can go wrong:

- **A bad image in PARAM** can leave the tablet in its bootloader. Three ways back, and the first
  must be in place before the others are needed: the rescue in BOOT
  ([t810/docs/RESCUE.md](t810/docs/RESCUE.md)), which puts the last loader known to work back by
  itself; the loader's installer, which puts a stock PARAM back (`t810-arm64-install unloader`);
  and a stock PARAM image flashed in download mode with Heimdall.
- **The warranty bit.** As in omarchy-tab-s2-t810, anything that runs here blows the tablet's Knox
  warranty bit for good.
- **Legacy bring-up root shell note.** Earlier upstream 2.1.0–2.3.0 `bootargs-bringup.dts` images
  exposed `t715.usbshell=1`; daily arguments (`t810/kernel/config/bootargs-daily.dts`) never carry an
  unauthenticated USB shell.
- **Frequencies and voltages.** The Exynos 5433 has no safe generic table. On this tablet,
  mainline's OPP tables are below what its chip needs: by 25 mV on the A57 and 50 mV on the A53 at
  1200 MHz, by up to 75 mV lower down. Every chip has its own group. A driver that scales a clock
  without its supply, or a table that is not the chip's own, computes wrong: wrong hashes, crashes,
  then a hang, with no message. The loader changes no clock and no voltage. The kernel patches
  scale nothing beyond what the 32-bit port validated, on the chip's own tables.
- **The chip check.** The board's CPU and GPU voltages are those of one chip (ASV table version 8,
  group 1). Since the kernel of omarchy-tab-s2 2.4.0 (patch `0019`) the kernel reads the chip's
  ASV fuses at boot. On any other chip, or with `exynos5433_asv.safe=1`, it removes the CPU and
  GPU frequency tables: both clusters then stay at the bootloader's 1.2 GHz, on that chip's own
  voltages, and the GPU at 160 MHz. Slower, never under-volted. The study:
  [t715/docs/ASV-STUDY.md](t715/docs/ASV-STUDY.md).
- **The partitions never to write**, in the words of `omarchy-tab-s2`: EFS,
  BOOTLOADER, PARAM and BOTA (Wi-Fi-only `SM-T810` has no RADIO, CDMA-RADIO, or m9kefs partitions). This port writes PARAM, where the loader's image lives,
  and CACHE, where the kernel's two slots live (`T8K1`). The rule about PARAM is the upstream exception,
  decided on 2026-11-24: the exploit is the case it did not cover.

## How this fork goes beyond upstream

[meowybnuuy/bnuuyloader](https://github.com/meowybnuuy/bnuuyloader) is a proof of concept for the Galaxy Note 4; [elkir0/bnuuyloader](https://github.com/elkir0/bnuuyloader) turned it into a daily port for the Galaxy Tab S2 8.0 LTE (`t715/`). This fork (`BruninTech/bnuuyloader-t810`) keeps `t715/` unmodified as reference and mirrors the complete bootloader + kernel stack under `t810/` for the **Galaxy Tab S2 9.7 Wi-Fi (`SM-T810` / `gts210wifi`)** against `T810XXS2DTK2`.

| | Upstream, the Note 4 / `t715/` (`SM-T715`) | `t810/` (`SM-T810`) |
|---|---|---|
| Bootloader & heap entry | Note 4 (`N910CXXS2DRI2`) -> `T715XXU2CRH1` forged heap head & free block | Rebuilt for `T810XXS2DTK2` `sboot.bin`: allocator `0x0204c7f0`, heap base `0x4601b000`, warm reset `0x0206008c`, storage reader `0x0206ba78` |
| Finding the place in S-Boot | S-Boot signature in `scan_sboot.py` | Verified via `sboot_profile.py` (152,865 instructions) and `build_kboot.py --prod --verify` on `T810XXS2DTK2` |
| Panel & Splash | `1440x2560` (Note 4) -> `1536x2048` (`T715` 8.0") | **`2048x1536`** landscape (`9.7"` `ANA38401` panel); `decode_and_draw` verified against `T810XXS2DTK2` |
| Kernel & Hardware | `t715/` 19 patches (`CM36652`, Shannon LTE modem) | `t810/` 18 patches (`CS5032` ALS, Wi-Fi-only `WM1814` audio, 5870 mAh / 48-pt thermistor / 4350 mV, no modem) |

## Releases

Upstream `t715-0.9.0` history from `elkir0/bnuuyloader` is preserved in [CHANGELOG.md](CHANGELOG.md), followed by the `SM-T810` port entries under `t810/`. No `PARAM` image is ever distributed; the arm64 rootfs lives in [BruninTech/omarchy-tab-s2-t810](https://github.com/BruninTech/omarchy-tab-s2-t810).

## Layout

| Path | What | From |
|---|---|---|
| `build.py`, `compiler_util.py`, `payload_layout.py`, `sboot_util.py`, `requirements.txt`, `src/`, `assets/`, `bnuuy.gif` | the Note 4 loader | upstream (`bnuuy`) |
| `t715/` | elkir0's Galaxy Tab S2 8.0 LTE (`SM-T715`) reference implementation (kept unmodified) | upstream (`elkir0`) |
| `t810/README.md` | the `SM-T810` loader: how it works, how to build & test it | this fork |
| `t810/loader/` | `SM-T810` loader sources (`scripts/`, `stage2/`, `el1/`, `art/`) configured for `T810XXS2DTK2` and `2048x1536` | this fork |
| `t810/rescue/` | rescue patch for `omarchy-tab-s2-t810`'s `boot/` (`t810.paramrescue`) | this fork |
| `t810/kernel/` | `patches/` (18 `SM-T810` patches on Linux 6.12.114), `README.md`, `test-kernel/`, `smp/`, `config/` | this fork |
| `t810/docs/` | `PORTING-PLAN.md`, `FINDINGS.md`, `GO-ARM64.md`, `SPLASH.md`, `RESCUE.md`, `PRODUCTION-LOADER.md`, `SMP-*.md`, `CPUFREQ-THERMAL.md`, `KERNEL-CONFIG.md`, `ROADMAP.md`, `CPUIDLE.md`, `ENERGY-MODEL.md`, `USB-OTG.md`, `ASV-STUDY.md` | this fork |
| `t810/tools/`, `t810/build-arm64.sh` | installer helpers and `SM-T810` kernel build script | this fork |
| the aarch64 Omarchy root image, health check, tests | in [BruninTech/omarchy-tab-s2-t810](https://github.com/BruninTech/omarchy-tab-s2-t810/tree/main/arm64) | `omarchy-tab-s2-t810` |
| `CHANGELOG.md` | release history (`SM-T810` port + upstream `t715` log) | this fork |
| `CREDITS.md` | attributions, upstream changes, and licences | this fork |
| `LICENSE` | MIT, Copyright (c) 2026 meowybnuuy | upstream |

## Upstream: bnuuyloader, by bnuuy

bnuuyloader is a proof of concept by meowybnuuy ("bnuuy"), for the Galaxy Note 4 (SM-N910C). It
abuses CVE-2026-21155, a vulnerability in the boot logo of Samsung's Exynos 5433 bootloader, to run
ARM64 code. Everything between the two marks below is bnuuy's README, word for word; only the
levels of its headings are lowered, so that it sits inside this section.

<!-- UPSTREAM-START -->
> [!NOTE]
> bnuuyloader is not intended for normal users yet, for now, it is intended for advanced users and developers. I've also only tested this on the Note 4 Exynos (N910C), you will probably have to make your own changes to make your device work, PRs are very much appreciated. \
> \
> The Note 4 with Qualcomm SoC **WILL NOT** work, as it's SoC is ARM32 entirely, while Exynos SoC is ARM64 (but limited to ARM32 in software).

<p align="center"><img src="https://github.com/meowybnuuy/bnuuyloader/blob/main/bnuuy.gif?raw=true" width="128" height="128"></p>
<h1 align="center">bnuuyloader</h1>

Bnuuys have invaded the Exynos 5433 SoC, allowing it to run ARM64 code!

### Why make this and how does it work?
I like the Note 4 Exynos (specifically N910C) quite a lot, in my opinion, it represents one of the last ever best Android phones released, due to all of the features it has. But, there is a problem preventing the SoC from aging very well, Samsung intentionally limited the SoC to ARM32 (ARMv7) in software, despite the SoC supporting ARM64.

This means that any OS is forced to use legacy ARM32 (ARMv7), which has been slowly phased out over time, making software compatibility worsen over time.

Making matters worse, the software which makes the SoC start in ARM32 is apart of the boot process, specifically S-Boot, which is signed by Samsung and therefore cannot be modified by anyone but Samsung.

However, thanks to [UnsignedChad's CVE-2026-21155](https://github.com/UnsignedChad/CVE-2026-21155-SVE-2026-3546), we can get code execution inside S-Boot, which runs in EL2, letting us run our own code early enough to switch the SoC back into ARM64 and implement our own tiny bootloader!

### Caveats
- Trusted Firmware-A does not exist, you will have to use legacy SMC calls to bring up the other cores, which means they will startup in ARM32 and you'll have to switch them to ARM64. This is very hacky, but it works. Also, the boot core is Cortex-A53.
- The bootloader is probably not very good, it was just enough to boot mainline Linux just enough in an Android boot image. My hope is that by getting this out, that it can be improved by others.
- Probably others I am forgetting...

### Building
To build a PARAM image (which contains bnuuyloader), you will need the `sboot.bin` and `param.bin` for your device (the S-Boot and PARAM must match the firmware on your device). You will also need LLVM/Clang to crosscompile the AArch32/AArch64 parts of bnuuyloader, as well as Python to run the build script.

You first need to install the dependencies `python3 -m pip install -r requirements.txt`, then you can run `python3 build.py --stock-param <path to original param> --sboot <path to original sboot>`. If everything goes right, it should build a `PARAM_bnuuyloader.tar`, which you can flash using Odin.

This has only been tested on the Note 4 Exynos, with firmware `N910CXXS2DRI2`, it may need adjusting for other firmwares, you may need to edit `payload_layout.py` if any issues occur.

Please bare in mind that bnuuyloader does not support booting AArch32 kernels, it is assumed that you are using bnuuyloader to only run AArch64 kernels, as that is the main point of bnuuyloader.

To boot an AArch64 kernel, you need to wrap it in an Android boot image (`boot.img`) and flash it to your device using Odin. However, you can also just change the boot image loading behavior to suit your needs better.

### LLM disclosure
Unfortunately, I must admit that LLM assistance was used in the making of bnuuyloader. If you are turned off by this, I am sorry. My intent *was/is* to get this out there so that perhaps more cleaner implementations could be done, it shouldn't be that painful. PRs are appreciated if you'd like to clean it up, although I feel as if this code is already pretty clean. In the middle of attempting to clean this project up, my Note 4 Exynos died.

My hope is that by disclosing this here that you will understand that I am trying to act in good faith by being honest about how it was used, I am not here to make arguments for or against LLM assistance.

I am not interested in being a shill for AI, if you are looking to promote this project on your AI-centric Twitter page or blog, please leave me alone, I am not interested in being a hypebeast.
<!-- UPSTREAM-END -->

## Credits and licence

- **[bnuuyloader](https://github.com/meowybnuuy/bnuuyloader), by bnuuy** (MIT): the idea of using
  the boot logo vulnerability to run 64-bit code on an Exynos 5433, the loader for the Galaxy
  Note 4, and the monitor call that makes it possible.
- **[UnsignedChad](https://github.com/UnsignedChad/CVE-2026-21155-SVE-2026-3546)**: the write-up
  and the proof of concept of CVE-2026-21155.
- **The Linux kernel developers**: the kernel that the patches of `t715/kernel/` and `t810/kernel/` are made of.
- **[Omarchy](https://omarchy.org)** and **[omarchy-mobile](https://github.com/derekross/omarchy-mobile)**,
  by Derek Ross: the desktop the image is built from.
- **[elkir0](https://github.com/elkir0)**: the port to the Galaxy Tab S2 (`SM-T715`), and
  [omarchy-tab-s2](https://github.com/elkir0/omarchy-tab-s2), whose architecture, loader design, and
  64-bit bring-up this `SM-T810` (`gts210wifi`) port adapts.

Upstream (`bnuuy`, and the Galaxy Tab S2 `SM-T715` port by [elkir0](https://github.com/elkir0) with
Claude Code) and this `SM-T810` (`gts210wifi`) port by [BruninTech](https://github.com/BruninTech)
with Gemini 4 Neon inside Google Antigravity were developed with AI coding agent assistance, with
hardware addresses, register tables, panel timings, and binary offsets derived and verified against
`T810XXS2DTK2`, LineageOS 18.1, and `t810.pit`. What is taken from upstream, what
is new, and the licence of every part: [CREDITS.md](CREDITS.md).
