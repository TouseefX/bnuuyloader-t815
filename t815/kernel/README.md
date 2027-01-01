# The kernel side of the arm64 port (SM-T815 / gts210ltexx)

Linux 6.12 arm64 patch series and board reference DT for the Samsung Galaxy Tab S2 9.7 LTE
(`SM-T815` / `SM-T815N0`, `gts210ltexx`), started by the `T8L1`/`T8LR` loader in
[../loader/](../loader/).

Combines:
- **From `t810/` (`gts210wifi`):** 9.7" `ANA38401` (`2048x1536` landscape, `197x147 mm`, 896 MHz DSI) panel, `5870 mAh` battery / `4350 mV` float voltage / 48-pt NTC thermistor spec, `synaptics,rmi4@20`, `tc300-keypad@20`, hall sensors, and `bcm4358` Wi-Fi/BT.
- **From `t715/` (`gts28ltexx`):** Shannon LTE modem (`0009` `modem_v1` arm64 build fix), Capella `CM36652` RGB/proximity sensor (`0017`, replacing Wi-Fi-only `CS5032`), and `gts210_wm1814` headset jack detection preserving **AIF2 baseband voice routing** (`0018`).

## Patches

| Patch | Source | Purpose |
|---|---|---|
| `0001` | shared | Exynos 5433 MCT without architected timer (`CNTFRQ_EL0 == 0`) |
| `0002` | shared | `samsung,exynos5433-el2` secondary CPU bring-up without PSCI (`SMC 0x82000400`) |
| `0003` | shared | dt-bindings for `samsung,exynos5433-el2` |
| `0004` | `t715`->`t815` | `exynos5433-gts210ltexx.dts` + SMP dtsi |
| `0005` | shared | Fix MPIDR affinity-level shift check for A53 secondaries |
| `0006` | shared | Silence frequency-invariance warning without architected timer |
| `0007` | `t715`->`t815` | Stage-1 A57 cap at 1.2 GHz (`cluster_a57_t815_opp_table`) |
| `0008` | `t715`->`t815` | Disable System MMUs for 64-bit boot without `OF_IOMMU` |
| `0009` | `t715` | `misc: modem_v1: build on arm64` (Shannon SS333 LTE modem) |
| `0010` | shared | CPU hot-unplug and suspend-to-RAM without PSCI |
| `0011` | shared | Per-core C2 cpuidle without PSCI |
| `0012` | `t715`->`t815` | Energy model dtsi (initial Exynos 5433 coefficients, pending T815 measurement) |
| `0013` | shared | `extcon: sm5502`: VBUSIN -> VBUSOUT for OTG |
| `0014` | shared | `power: supply: sm5703`: USB OTG 5V/1.2A boost |
| `0015` | `t715`->`t815` | `dwc3` OTG dual-role dtsi |
| `0016` | `t715`->`t815` | MFC v8 clocked from `ACLK_MFC_400` |
| `0017` | `t715` | `iio: light: cm36652` Capella CM36652 ALS/prox at `0x60` (NOT `cs5032`) |
| `0018` | `t715`->`t815` | `ASoC: samsung: gts210_wm1814` jack detect + **AIF2 LTE baseband voice routing** |
| `0019` | shared | `exynos5433` ASV fuse guard (fail-closed safe mode until T815 `CHIPID2` profiled) |
| `0020` | new (`t815`) | Combined `exynos5433-gts210ltexx-hw.dtsi` (ANA38401 + 5870 mAh + CM36652 + modem guard) |

## Caveats before compiling/flashing
- Extract exact `cp-shmem` / `cp-guard` reserved-memory nodes, `cm36652@60` bus/GPIO wiring, `ana38401` pins, and the 48-point NTC thermistor table from a stock `SM-T815` / `SM-T815N0` `boot.img` DTB before enabling `CONFIG_SEC_MODEM_V1=m` or charging tuning.
- `dts/exynos5433-gts210ltexx-hw.dtsi` is syntax-checked with `dtc`; full Linux 6.12 build requires the `omarchy-tab-s2-t815` base kernel tree (not bundled here).
