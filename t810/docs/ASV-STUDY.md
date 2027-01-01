# Study: Exynos 5433 ASV Voltage Selection (Galaxy Tab S2 9.7 Wi-Fi, SM-T810)

> **SM-T810 (`gts210wifi` / `T810XXS2DTK2`) Port Note:** This document is ported from elkir0's upstream `SM-T715` (`t715/`) study on the shared Exynos 5433 SoC. Measurements dated Nov 2026 reflect upstream `SM-T715` hardware runs; physical first-boot validation on `SM-T810` (`gts210wifi`, Wi-Fi-only, no cellular modem) is pending.


> **About this study.** It was written on 2026-11-28 for the kernel's ASV guard (patch `0019`,
> `drivers/soc/samsung/exynos5433-atlas-asv.c`), whose comments cite its sections. The guard
> follows round 2, section R2.4.2, with its strict choices: table version 8 only, and every
> subgroup equal to 1. Where round 2 and round 1 differ (the version-to-table mapping of
> section 1.3, for one), round 2 is right. The paths name the study's working copies:
> `reference/project/` holds files of omarchy-tab-s2 (`CPUFREQ.md` is its
> `docs/hardware/CPUFREQ.md`) and of this fork; `reference/stock/` the ASV files of an early
> Meizu MX4 Pro kernel; `reference/stock-samsung/` those of Samsung's SM-N915 (Galaxy Note Edge)
> kernel and of the SpaceLemon-N910H kernel (Galaxy Note 4). Line numbers are those copies'.
> Only one SM-T810 has been read: the reference tablet's chip (table version 8, group 1).

This document examines how Samsung's Exynos 5433 Adaptive Supply Voltage (ASV) code decodes factory fuses and chooses operating voltages, compares the stock sources in `reference/stock/` against the reference SM-T810 tablet's logged voltages in `reference/project/`, and recommends a Linux design and test plan.

## Summary Finding: `reference/stock/` Does Not Match the Tablet's Table Version 8

Before using any table below, one critical source discrepancy must be stated plainly:

- The reference SM-T810 chip is fused to **ASV table version 8**, **group 1** on every domain, fuse word `0x33010008` at `0x1000400C` (`reference/project/CPUFREQ.md:104`, `reference/project/installer-golden_asv.sh:17-19`). Its stock Samsung 3.10.9 kernel uses table **`v3`** plus `CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND` (`reference/project/CPUFREQ.md:290-293`), from a later `kernel_universal5433` tree containing four table sets (`v0`, `v1`, `v2`, `v3`) (`reference/project/exynos5433-gts210wifi-gpufreq.dtsi:46-47`).
- `reference/stock/` (from an early Meizu MX4 Pro kernel) contains **only table `V0`** (`reference/stock/asv-exynos5433.h:112-196`, 198 lines total) and an early CAL snapshot (`reference/stock/asv-exynos5433_cal.c`, 324 lines) plus an older, incomplete 2013 pre-CAL file (`reference/stock/asv-exynos5433.c`, 913 lines). It has **no `v1`, `v2`, or `v3` tables**, **no 700 MHz G3D entry**, **no ABB tables**, **no EMA fuse decoding**, **no NEON workaround**, and a 3-bit version mask (`& 0x7`, `asv-exynos5433_cal.c:67`) that truncates table version 8 to `0`.
- **Group 1 check fails against `reference/stock/asv-exynos5433.h`:** on ATLAS (A57), `g_uVtableEgl_V0` group 1 is **25,000–75,000 µV below** the reference chip's logged stock voltages at every frequency (even V0 group 0 is 12,500–62,500 µV below the reference chip's group 1). On APOLLO (A53), `g_uVtableKfc_V0` group 1 is **37,500–62,500 µV below** the reference chip at 1000–1300 MHz and **12,500–25,000 µV above** at 400–700 MHz. On G3D, `g_uVtableG3d_V0` lacks 700 MHz and is **50,000–112,500 µV above** the reference chip at 160–600 MHz.
- Therefore, **`reference/stock/asv-exynos5433.h` cannot be used to generate voltages for a table-version-8 SM-T810.** The complete `v0`–`v3` voltage tables, ABB tables, EMA fields, and NEON workaround must be extracted from the tablet's real stock source (`kernel_universal5433` / Samsung SM-T810 GPL drop) before supporting any non-reference unit.

---

## 1. How the Stock Code Finds the ASV Group

### 1.1 Two Incompatible Generations Inside `reference/stock/`

`reference/stock/` contains two separate implementations that do not compile together:

1. **Pre-CAL driver (`reference/stock/asv-exynos5433.c`, Copyright 2013; `reference/stock/asv-exynos.h`, Copyright 2012):**
   - Defines register macros at `S5P_VA_CHIPID2 + 0x10` (ARM), `+0x14` (KFC), `+0x18` (G3D/MIF), `+0x1C` (INT/ISP), `+0x20` (`ASV_TBL_VER_EMA_REG`, 2-bit mask `0x3`, accepting only `ASV_VER_050 = 0` or `ASV_VER_100 = 1`) (`asv-exynos5433.c:41-75,121-124,341`).
   - Checks fused status in `CHIP_ID2_REG = S5P_VA_CHIPID + 0x4`, bit 3 (`ASV_GRP_EFUSE_SHIFT = 3`, mask `0x1`), and reads 8-bit `IDS_EGL` at `S5P_VA_CHIPID3 + 0x0` (`asv-exynos5433.c:34-39,894-907`).
   - This file is incomplete: `exynos5433_init_asv()` (`asv-exynos5433.c:890-913`) never reads `ASV_*_SPEED_GRP_REG` or `ASV_TBL_VER_EMA_REG` and never populates `*_fused_info` or `asv_ref_info.asv_version`. It also references `arm_asv_volt_info`, `arm_asv_abb_info`, `arm_asv_ids_info`, etc., which do not exist in `reference/stock/asv-exynos5433.h`.

2. **CAL V0 snapshot (`reference/stock/asv-exynos5433_cal.c` + `reference/stock/asv-exynos5433.h`, Copyright 2014):**
   - This is the ancestor of the production `kernel_universal5433` CAL code cited throughout `reference/project/CPUFREQ.md`. Its `CHIPID_ASV_TBL_BASE` offsets (`+0x0000`, `+0x0004`, `+0x0008`, `+0x000C`) match the physical addresses read on the SM-T810 (`CPUFREQ.md:319-323,755`).

### 1.2 Physical Fuse Words and Bit Layout

Physical base addresses confirmed on the SM-T810 (`CPUFREQ.md:319-323,755-757`; `exynos5433-gts210wifi-cpufreq.dtsi:176-183`; `exynos5433-soc.dtsi:363-367,915-917`):

- **`CHIPID_ASV_TBL_BASE` (`CHIPID2`) = `0x10004000`** (`CPUFREQ.md:322-323`). Note: mainline `reference/project/exynos5433-soc.dtsi:363-367` only maps `chipid@10000000` with size `0x100`, so `0x10004000` is outside mainline's existing `chipid` DT node.
- **`CHIPID_ABBG_BASE` (PMU) = `0x105C0000`** (`CPUFREQ.md:323`; `exynos5433-soc.dtsi:915-917`, size `0x5008`).
- **`SYSREG_EGL_BASE` = `0x11810000`** (`exynos5433-gts210wifi-cpufreq.dtsi:176-178`).

Per-domain group and lock-voltage fuse words (`g_uBaseAddrTable`, `asv-exynos5433_cal.c:30-38`; confirmed on hardware for `0x10004000` and `0x10004004` at `CPUFREQ.md:319,755,773`):

| Physical address | Offset | Domain | Subgrp 0 bits | Subgrp 1 bits | Subgrp 2 bits | Lock voltage bits | Source |
|---|---|---|---|---|---|---|---|
| `0x10004000` | `+0x0000` | ATLAS (`SYSC_DVFS_EGL`) | `[3:0]` | `[7:4]` | `[11:8]` | `[15:12]` | `asv-exynos5433_cal.c:31`; `CPUFREQ.md:755` |
| `0x10004000` | `+0x0000` | APOLLO (`SYSC_DVFS_KFC`) | `[19:16]` | `[23:20]` | `[27:24]` | `[31:28]` | `asv-exynos5433_cal.c:32`; `CPUFREQ.md:755` |
| `0x10004004` | `+0x0004` | G3D (`SYSC_DVFS_G3D`) | `[3:0]` | `[7:4]` | `[11:8]` | `[15:12]` | `asv-exynos5433_cal.c:33`; `CPUFREQ.md:319` |
| `0x10004004` | `+0x0004` | MIF (`SYSC_DVFS_MIF`) | `[19:16]` | `[23:20]` | `[27:24]` | `[31:28]` | `asv-exynos5433_cal.c:34` |
| `0x10004008` | `+0x0008` | INT (`SYSC_DVFS_INT`) | `[3:0]` | `[7:4]` | `[11:8]` | `[15:12]` | `asv-exynos5433_cal.c:35` |
| `0x10004008` | `+0x0008` | CAM (`SYSC_DVFS_CAM`) | `[19:16]` | `[23:20]` | `[27:24]` | `[31:28]` | `asv-exynos5433_cal.c:36` |

Additional control fuse words:

| Physical address | Field / meaning | In `reference/stock/` | On SM-T810 (`reference/project/`) |
|---|---|---|---|
| `0x1000400C` | Table version, fused flag, ATLAS EMA fields | `asv-exynos5433_cal.c:65-70` reads only `& 0x7` (bits `[2:0]`) as table version. | Reads **`0x33010008`** (`CPUFREQ.md:104,234`; `installer-golden_asv.sh:17-19`): table version **8** (low nibble `0x8`, requiring ≥4 bits, not `& 0x7`), fused flag (`CPUFREQ.md:104`, bit 16 = 1 in `0x00010000`), and two EMA fields both = **3** (`0x33......`, cited at `CPUFREQ.md:234` from `kernel_universal5433` `cal.c:133-134`). |
| `0x10004010` | Bit 20 | **Absent** from `reference/stock/`. | Checked in P1 (`CPUFREQ.md:755,773`, citing `kernel_universal5433` `cal.c:110-115`); reads `0` on reference chip. Exact meaning not recorded in `reference/`. |
| `0x1000403C` | Bit 21 (ATLAS max freq limit) | **Absent** from `reference/stock/`. | Checked in P1 (`CPUFREQ.md:329,755,773`, citing `kernel_universal5433` `cal.c:518-524`); reads `0` on reference chip ("ATL max frequency limited" when set). |
| `PKG_ID` | Bit 3 (`g_uGroupFuse`), bits `[6:4]` (`g_uPopType`) | `asv-exynos5433_cal.c:82-83` reads `GetBits(PKG_ID, 3, 0x1)` for fused flag and `GetBits(PKG_ID, 4, 3)` for DRAM size (2 vs 3 GB, `:60-63`). | `CPUFREQ.md:104` indicates the fused flag on T810 is read from `0x1000400C` (`0x33010008`). |
| `CHIPID_ABB_TBL_BASE` | Bits `[7:0]` (`IDS_EGL`) | `asv-exynos5433_cal.c:72-75` reads 8-bit IDS for unfused fallback. | Not used on the reference chip (which is fused). |

### 1.3 Decoding Table Version, Subgroups, and Voltage Lock

1. **Fused vs. unfused (`asv-exynos5433_cal.c:205-217`):**
   - If `CHIPID_IsFusedSpeedGroup()` is non-zero (fused chip): `DVFS_GetAsvGroup(id, eLvl)` selects `subgrp = DVFS_GetMatchSubGroup(id, eLvl)` (`0`, `1`, or `2`) and extracts the 4-bit nibble `0..15` at `g_uBaseAddrTable[id][1 + subgrp]` from `g_uBaseAddrTable[id][0]`.
   - If unfused (`0`): `DVFS_GetAsvGroup()` ignores `id` and `eLvl` and calls `DVFS_GetIdsGroup()` (`asv-exynos5433_cal.c:130-151`), which maps the 8-bit `IDS_EGL` monotonically onto groups **1 through 15** across all six domains (`<=20 -> 1`, `>20 -> 2`, `>25 -> 3`, `>30 -> 4`, `>36 -> 5`, `>43 -> 6`, `>51 -> 7`, `>60 -> 8`, `>70 -> 9`, `>81 -> 10`, `>93 -> 11`, `>106 -> 12`, `>120 -> 13`, `>135 -> 14`, `>140 -> 15`; group `0` is never returned by `DVFS_GetIdsGroup()`).

2. **Per-domain subgroup boundaries (`DVFS_GetMatchSubGroup`, `asv-exynos5433_cal.c:153-187`; level-to-frequency map in `asv-exynos5433.h:25-110`):**

   | Domain | Subgrp 0 (high) | Subgrp 1 (mid) | Subgrp 2 (low) | Source |
   |---|---|---|---|---|
   | ATLAS (`EGL`) | `eLvl <= L8` (≥ 1700 MHz) | `L9..L13` (1600–1200 MHz) | `>= L14` (≤ 1100 MHz) | `asv-exynos5433_cal.c:158-161`, `.h:25-50` |
   | APOLLO (`KFC`) | `eLvl <= L8` (≥ 1200 MHz) | `L9..L13` (1100–700 MHz) | `>= L14` (≤ 600 MHz) | `asv-exynos5433_cal.c:162-165`, `.h:52-72` |
   | G3D | `eLvl <= L2` (≥ 500 MHz in V0) | `L3..L4` (420–350 MHz in V0) | `>= L5` (≤ 266 MHz in V0) | `asv-exynos5433_cal.c:166-169`, `.h:74-82` *(note: adding 700 MHz at L0 in later tables shifts indices unless `eLvl` thresholds also shifted)* |
   | MIF | `eLvl <= L2` | `L3..L5` | `>= L6` | `asv-exynos5433_cal.c:170-173`, `.h:84-94` *(comment `:171` mentions L0=1066/L1=933/L2=825 while V0 table starts at `[0]=825`)* |
   | INT | `eLvl <= L0` (400 MHz) | `L1..L3` (333–200 MHz) | `>= L4` (≤ 160 MHz) | `asv-exynos5433_cal.c:174-177`, `.h:96-104` |
   | CAM | `eLvl <= L0` (552 MHz) | `L1..L2` (551–400 MHz) | `>= L3` (333 MHz) | `asv-exynos5433_cal.c:178-181`, `.h:105-110` |

   The same frequency thresholds appear in the older `asv-exynos5433.c:108-119` (`EGL >= 1700 / 1200`, `KFC >= 1200 / 700`, `G3D >= 500 / 350`, `MIF >= 825 / 413`, `INT >= 400 / 200`, `ISP >= 333 / 222`).

3. **Voltage lock floor (`DVFS_GetLockingVoltage`, `asv-exynos5433_cal.c:190-203,245-248`):**
   - Reads the 4th nibble (`bits [15:12]` or `[31:28]`) of each domain's fuse word (`lockvalue`).
   - When non-zero, imposes a minimum voltage floor: `if (uLockVolt > uVolt) uVolt = uLockVolt;` (`:247-248`).
   - **Bug in `reference/stock/asv-exynos5433_cal.c:198,200`:** writes `85000 + lockvalue * 25000` (EGL) and `70000 + lockvalue * 25000` (others) — missing a trailing zero on the microvolt base (`850000` and `700000`), which makes `uLockVolt` at most 460 mV and dead code. Compare `asv-exynos5433.c:83-106,195-233`, where `1..4` on EGL map to `875,000..950,000 µV` and `1..7` on KFC/G3D/MIF/INT/ISP map to `725,000..875,000 µV` (`base + lockvalue * 25,000 µV`).

4. **Table version selection:**
   - `reference/stock/asv-exynos5433_cal.c:232-238` **never calls `CHIPID_GetAsvTableVersion()`**; it unconditionally indexes `g_uVtable*_V0`.
   - In the tablet's real stock tree (`kernel_universal5433`), `asv.h` has four table sets (`v0`, `v1`, `v2`, `v3`) (`exynos5433-gts210wifi-gpufreq.dtsi:46-47`):
     - Table versions `0–1` use `v0` and cap G3D at 550 MHz (`gpufreq.dtsi:126-127`).
     - Table versions `2–4` use `v1` (G3D 700 MHz = 1,162,500 µV at group 0, `gpufreq.dtsi:56,67-68`).
     - Table version `8` (the reference T810) uses **`v3`** (`CPUFREQ.md:290-292`).
     - Mapping for versions `5–7` and `>= 9` is not recorded in `reference/`.

### 1.4 Special Cases, ABB, EMA, and Workarounds

- **NEON workaround (`CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND`):** Absent from `reference/stock/`. In the tablet's stock kernel (`kernel_universal5433`, `cal.c:346-352`, enabled in `lineage_gts210wifi_defconfig:431`), it adds **+25,000 µV** to ATLAS (A57) at **700, 800, and 900 MHz** above the `v3` table (`CPUFREQ.md:290-293`). Confirmed in the reference chip's boot log (`CPUFREQ.md:277-279`).
- **Cold temperature offset:** Handled outside CAL by the cpufreq and Mali drivers, adding **+37,500 µV** when the TMU reports `TMU_COLD` / `GPU_COLD` (sensor ≤ 19 °C, or during GPU suspend) (`CPUFREQ.md:235,302-310`; `gpufreq.dtsi:48-53`). Mainline has no cold notification, so the board dtsi bakes +37,500 µV permanently into A57 OPPs > 1.2 GHz (`cpufreq.dtsi:132-147`) and all G3D OPPs (`gpu.dtsi:73-126`).
- **ABB (Adaptive Body Bias):**
  - PMU registers (`asv-exynos5433_cal.c:21-28`): `0x105C0780` (ATLAS/EGL), `0x105C0784` (APOLLO/KFC), `0x105C0788` (INT and CAM), `0x105C078C` (MIF), `0x105C0790` (G3D).
  - Register write (`asv-exynos5433_cal.c:293-304`): `ABB_BYPASS` (255) writes `0`; active level writes `(1 << 31) | (1 << 7) | (eAbb & 0x1f)` (e.g., level 8 = `ABB_X100` → `0x80000088`). (The older `asv-exynos.h:46-58` wrote `0x80000000` for bypass.)
  - `reference/stock/asv-exynos5433_cal.c:281-286` is a stub returning `ABB_BYPASS` for everything. On the real SM-T810 stock kernel (`CPUFREQ.md:107,232-233,775-776,998-999`), A57 uses ABB level 8 (`0x80000088`) at every level ≤ 1.9 GHz, A53 uses bypass (`0`), and G3D uses a non-bypass ABB value. Sboot leaves A57 ABB in bypass (`0x00000000`, `CPUFREQ.md:776`), so mainline requires `exynos5433-atlas-asv` (`cpufreq.dtsi:176-183`) and `t810-g3d-abb` (`CPUFREQ.md:232,1100`) to set stock's ABB.
- **EMA (Extra Margin Adjustment, ATLAS only):**
  - Register `SYSREG_EGL + 0x330` = `0x11810330`, fields at bits `[22:20]` and `[10:8]` (`asv-exynos5433_cal.c:314-322`; `CPUFREQ.md:234,757,999`).
  - `reference/stock/asv-exynos5433_cal.c:80,316-321` is broken: it loads `IDS_EGL` into `g_uDynamicEmaEGL1` and has a bitwise-NOT typo (`tmp |= ~(value << 20 | value << 8);` at `:320`).
  - On the real SM-T810 (`CPUFREQ.md:234,777,787,999`), stock reads two EMA fields from `0x1000400C` (defaulting to `2` if fused `0`), which are both `3` in `0x33010008`, and writes `0x00310310` (sboot leaves `0x00210210` = EMA 2).
- **Frequency-cap fuse / version limits:**
  - `0x1000403C` bit 21 limits ATLAS max frequency (`CPUFREQ.md:329,755`).
  - Table versions 0–1 cap G3D at 550 MHz (`gpufreq.dtsi:126-127`).

---

## 2. Voltage Tables and Group-1 Check

All voltages below are in **microvolts (µV)** on the S2MPS13 6,250 µV step grid (`CPUFREQ.md:296-297`; `gpufreq.dtsi:72-73`).

### 2.1 Availability of Tables by Version

| Table set (`asv.h`) | Fused versions | Presence in `reference/` | Confirmation status |
|---|---|---|---|
| **`V0`** | `0–1` (`gpufreq.dtsi:126`) | **Full 16-group tables** in `reference/stock/asv-exynos5433.h:112-196` (no G3D 700 MHz). | G3D `G0` at 160–600 MHz matches `gpufreq.dtsi:57-63`. **Does NOT match reference T810 (v8, G1).** |
| **`v1`** | `2–4` (`gpufreq.dtsi:68`) | **Missing** from `reference/stock/`. Only G3D 700 MHz `G0` = `1162500` cited (`gpufreq.dtsi:56`). | Unconfirmed except single cited G3D cell. |
| **`v2`** | Unknown | **Missing** from `reference/stock/`. | Unconfirmed. |
| **`v3`** | `8` (and possibly others) (`CPUFREQ.md:290`) | **Missing** from `reference/stock/`. Only **group 1** (plus NEON workaround on A57 700–900 MHz) is documented in `reference/project/CPUFREQ.md:265-282` and `exynos5433-gts210wifi-{cpu,gpu}*.dtsi`. | **Group 1 confirmed** by 14–16 identical Samsung 3.10.9 boot logs on the reference SM-T810 (`CPUFREQ.md:261-262`). Groups `0` and `2–15` are **missing** and must not be guessed from V0. |

### 2.2 ATLAS (Cortex-A57 / EGL)

#### Table V0 (every group, `reference/stock/asv-exynos5433.h:25-50,112-137`) — *NOT confirmed for T810 v8*

Board dtsi frequencies (`reference/project/exynos5433-gts210wifi-cpufreq.dtsi:106-147`):

| MHz | Lvl | Source line | G0 | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 | G13 | G14 | G15 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1500 | L10 | `:123` | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 |
| 1400 | L11 | `:124` | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 |
| 1300 | L12 | `:125` | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 925000 | 912500 | 912500 |
| 1200 | L13 | `:126` | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 937500 | 925000 | 925000 | 925000 | 912500 | 912500 |
| 1100 | L14 | `:127` | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 950000 | 937500 | 925000 | 925000 | 925000 | 925000 | 925000 | 912500 | 912500 |
| 1000 | L15 | `:128` | 987500 | 975000 | 962500 | 950000 | 937500 | 937500 | 925000 | 925000 | 912500 | 912500 | 912500 | 912500 | 912500 | 912500 | 900000 | 900000 |
| 900 | L16 | `:129` | 950000 | 937500 | 925000 | 925000 | 925000 | 925000 | 912500 | 912500 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 |
| 800 | L17 | `:130` | 925000 | 912500 | 912500 | 912500 | 912500 | 912500 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 |

Other stock frequencies logged in `CPUFREQ.md:267-279` (omitted from `cpufreq.dtsi`):

| MHz | Lvl | Source line | G0 | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 | G13 | G14 | G15 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1900 | L6 | `:119` | 1275000 | 1262500 | 1250000 | 1237500 | 1225000 | 1212500 | 1200000 | 1187500 | 1175000 | 1162500 | 1150000 | 1137500 | 1125000 | 1112500 | 1100000 | 1087500 |
| 1800 | L7 | `:120` | 1225000 | 1212500 | 1200000 | 1187500 | 1175000 | 1162500 | 1150000 | 1137500 | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 |
| 1700 | L8 | `:121` | 1187500 | 1175000 | 1162500 | 1150000 | 1137500 | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 |
| 1600 | L9 | `:122` | 1150000 | 1137500 | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 |
| 700 | L18 | `:131` | 925000 | 912500 | 912500 | 912500 | 912500 | 912500 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 |

#### Table Version 8 (stock `v3` + NEON workaround) — *Only G1 confirmed; G0 and G2–G15 missing from `reference/`*

| MHz | In board dtsi? | Stock V0 G1 (`asv-exynos5433.h`) | Confirmed v8 G1 (`CPUFREQ.md:267-279`) | Board `cpufreq.dtsi` (`:106-147`) | Diff: V0 G1 vs v8 G1 | Diff: V0 G1 vs board dtsi | Diff: board dtsi vs v8 G1 | Mainline `soc.dtsi` (`:284-348`) |
|---:|:---:|---:|---:|---:|---:|---:|---:|---:|
| 1900 | no | 1262500 | 1300000 | — | **−37500** | — | — | 1262500 |
| 1800 | no | 1212500 | 1262500 | — | **−50000** | — | — | 1212500 |
| 1700 | no | 1175000 | 1225000 | — | **−50000** | — | — | 1175000 |
| 1600 | no | 1137500 | 1175000 | — | **−37500** | — | — | 1137500 |
| 1500 | **yes** | 1112500 | 1137500 | 1175000 | **−25000** | **−62500** | +37500 *(cold margin)* | 1125000 |
| 1400 | **yes** | 1087500 | 1112500 | 1150000 | **−25000** | **−62500** | +37500 *(cold margin)* | 1087500 |
| 1300 | **yes** | 1062500 | 1087500 | 1125000 | **−25000** | **−62500** | +37500 *(cold margin)* | 1062500 |
| 1200 | **yes** | 1037500 | 1062500 | 1062500 | **−25000** | **−25000** | 0 | 1037500 |
| 1100 | **yes** | 1012500 | 1037500 | 1037500 | **−25000** | **−25000** | 0 | 1012500 |
| 1000 | **yes** | 975000 | 1012500 | 1012500 | **−37500** | **−37500** | 0 | 975000 |
| 900 | **yes** | 937500 | 1012500 *(+25 mV NEON)* | 1012500 | **−75000** | **−75000** | 0 | 937500 |
| 800 | **yes** | 912500 | 987500 *(+25 mV NEON)* | 987500 | **−75000** | **−75000** | 0 | 912500 |
| 700 | no *(PLL P=3)* | 912500 | 962500 *(+25 mV NEON)* | — | **−50000** | — | — | 912500 |

Note: mainline `reference/project/exynos5433-soc.dtsi:284-348` equals `reference/stock/asv-exynos5433.h` V0 group 1 at 14 of 15 OPPs (500–1900 MHz), differing only at 1500 MHz (`1125000` vs `1112500`, +12,500 µV).

---

### 2.3 APOLLO (Cortex-A53 / KFC)

#### Table V0 (every group, `reference/stock/asv-exynos5433.h:52-72,139-159`) — *NOT confirmed for T810 v8*

Board dtsi frequencies (`reference/project/exynos5433-gts210wifi-cpufreq.dtsi:59-99`):

| MHz | Lvl | Source line | G0 | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 | G13 | G14 | G15 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1200 | L8 | `:148` | 1125000 | 1112500 | 1087500 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 |
| 1100 | L9 | `:149` | 1087500 | 1075000 | 1050000 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 887500 | 875000 |
| 1000 | L10 | `:150` | 1062500 | 1050000 | 1025000 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 887500 | 875000 | 862500 | 850000 |
| 900 | L11 | `:151` | 1037500 | 1025000 | 1000000 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 887500 | 875000 | 862500 | 850000 | 837500 | 825000 |
| 800 | L12 | `:152` | 1012500 | 1000000 | 975000 | 950000 | 937500 | 925000 | 912500 | 900000 | 887500 | 875000 | 862500 | 850000 | 837500 | 825000 | 812500 | 800000 |
| 600 | L14 | `:154` | 962500 | 950000 | 925000 | 900000 | 887500 | 875000 | 862500 | 850000 | 837500 | 825000 | 812500 | 800000 | 800000 | 800000 | 800000 | 800000 |
| 500 | L15 | `:155` | 937500 | 925000 | 900000 | 875000 | 862500 | 850000 | 837500 | 825000 | 812500 | 800000 | 800000 | 800000 | 800000 | 800000 | 800000 | 800000 |
| 400 | L16 | `:156` | 912500 | 900000 | 875000 | 850000 | 837500 | 825000 | 812500 | 800000 | 800000 | 800000 | 800000 | 800000 | 800000 | 800000 | 800000 | 800000 |

Other stock frequencies logged in `CPUFREQ.md:273,279` (omitted from `cpufreq.dtsi`):

| MHz | Lvl | Source line | G0 | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 | G13 | G14 | G15 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1300 | L7 | `:147` | 1162500 | 1150000 | 1125000 | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 |
| 700 | L13 | `:153` | 987500 | 975000 | 950000 | 925000 | 912500 | 900000 | 887500 | 875000 | 862500 | 850000 | 837500 | 825000 | 812500 | 800000 | 800000 | 800000 |

#### Table Version 8 (stock `v3`) — *Only G1 confirmed; G0 and G2–G15 missing from `reference/`*

| MHz | In board dtsi? | Stock V0 G1 (`asv-exynos5433.h`) | Confirmed v8 G1 (`CPUFREQ.md:273-282`) | Board `cpufreq.dtsi` (`:59-99`) | Diff: V0 G1 vs v8 G1 | Diff: V0 G1 vs board dtsi | Diff: board dtsi vs v8 G1 | Mainline `soc.dtsi` (`:238-282`) |
|---:|:---:|---:|---:|---:|---:|---:|---:|---:|
| 1300 | no | 1150000 | 1212500 | — | **−62500** | — | — | 1150000 |
| 1200 | **yes** | 1112500 | 1162500 | 1162500 | **−50000** | **−50000** | 0 | 1112500 |
| 1100 | **yes** | 1075000 | 1125000 | 1125000 | **−50000** | **−50000** | 0 | 1112500 |
| 1000 | **yes** | 1050000 | 1087500 | 1087500 | **−37500** | **−37500** | 0 | 1075000 |
| 900 | **yes** | 1025000 | 1025000 | 1025000 | 0 | 0 | 0 | 1050000 |
| 800 | **yes** | 1000000 | 1000000 | 1000000 | 0 | 0 | 0 | 1000000 |
| 700 | no *(PLL P=3)* | 975000 | 962500 | — | +12500 | — | — | 975000 |
| 600 | **yes** | 950000 | 937500 | 937500 | +12500 | +12500 | 0 | 950000 |
| 500 | **yes** | 925000 | 912500 | 912500 | +12500 | +12500 | 0 | 925000 |
| 400 | **yes** | 900000 | 875000 | 875000 | +25000 | +25000 | 0 | 900000 |

---

### 2.4 G3D (Mali-T760 GPU)

#### Table V0 (every group, `reference/stock/asv-exynos5433.h:74-82,161-169`) — *700 MHz absent; NOT confirmed for T810 v8*

Board dtsi frequencies (`reference/project/exynos5433-gts210wifi-gpu.dtsi:88-126` and `exynos5433-gts210wifi-gpufreq.dtsi:87-134`):

| MHz | Lvl | Source line | G0 | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 | G13 | G14 | G15 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 700 | — | — | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A |
| 600 | L0 | `:162` | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1012500 | 1000000 | 1000000 | 987500 | 987500 | 975000 | 975000 | 962500 |
| 550 | L1 | `:163` | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 987500 | 975000 | 975000 | 962500 | 962500 | 950000 | 950000 | 937500 |
| 500 | L2 | `:164` | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 962500 | 950000 | 950000 | 937500 | 937500 | 925000 | 925000 | 912500 |
| 420 | L3 | `:165` | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 937500 | 925000 | 925000 | 912500 | 912500 | 900000 | 900000 | 887500 |
| 350 | L4 | `:166` | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 912500 | 900000 | 900000 | 887500 | 887500 | 875000 | 875000 | 862500 |
| 266 | L5 | `:167` | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 912500 | 900000 | 900000 | 887500 | 887500 | 875000 | 875000 | 862500 |
| 160 | L6 | `:168` | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 912500 | 900000 | 900000 | 887500 | 887500 | 875000 | 875000 | 862500 |

#### Table Version 8 (stock `v3`) vs V0, Board `gpu.dtsi`, and Envelope `gpufreq.dtsi`

The active board file `reference/project/exynos5433-gts210wifi-gpu.dtsi:73-126` carries the reference chip's stock v8 group-1 voltage **plus 37,500 µV** cold margin (cross-checked at 420 MHz: `CPUFREQ.md:251` logs stock 420 MHz = `937,500 µV`, and `gpu.dtsi:105` has `937,500 + 37,500 = 975,000 µV`). The unused `exynos5433-gts210wifi-gpufreq.dtsi:44-63,87-134` carries `max(v0..v3, G0) + 37,500 µV`.

| MHz | Stock V0 G1 (`asv-exynos5433.h`) | Implied stock v8 G1 (`gpu.dtsi` − 37.5 mV) | Active `gpu.dtsi` (`:88-126`) | Envelope `gpufreq.dtsi` (`:87-134`) | Diff: V0 G1 vs stock v8 G1 | Diff: V0 G1 vs `gpu.dtsi` | Mainline `soc.dtsi` (`:1199-1234`) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 700 | **N/A** | 1137500 | 1175000 | 1200000 *(v1 G0 1162500 + 37.5 mV)* | **N/A** | **N/A** | 1150000 |
| 600 | 1087500 | 1037500 | 1075000 | 1137500 *(v0 G0 1100000 + 37.5 mV)* | +50000 | +12500 | 1150000 |
| 550 | 1062500 | 987500 | 1025000 | 1112500 *(v0 G0 1075000 + 37.5 mV)* | +75000 | +37500 | 1125000 |
| 500 | 1037500 | 962500 | 1000000 | 1087500 *(v0 G0 1050000 + 37.5 mV)* | +75000 | +37500 | 1075000 |
| 420 | 1012500 | **937500** *(confirmed `CPUFREQ.md:251`)* | 975000 | 1062500 *(v0 G0 1025000 + 37.5 mV)* | +75000 | +37500 | 1025000 |
| 350 | 987500 | 912500 | 950000 | 1037500 *(v0 G0 1000000 + 37.5 mV)* | +75000 | +37500 | 1025000 |
| 266 | 987500 | 887500 | 925000 | 1037500 *(v0 G0 1000000 + 37.5 mV)* | +100000 | +62500 | 1000000 *(267 MHz)* |
| 160 | 987500 | 875000 | 912500 | 1037500 *(v0 G0 1000000 + 37.5 mV)* | +112500 | +75000 | 1000000 |

### 2.5 Group-1 Check Summary (and MIF/INT Spot Check)

1. **`exynos5433-gts210wifi-cpufreq.dtsi` vs `CPUFREQ.md` §3.2 (reference chip stock v8 G1):**
   - **APOLLO (A53, 8 OPPs 400–1200 MHz excluding 700 MHz):** exact match at all 8 frequencies.
   - **ATLAS (A57, 8 OPPs 800–1500 MHz):** exact match at 800–1200 MHz; exactly `+37,500 µV` (intentional cold margin, `cpufreq.dtsi:132`, `CPUFREQ.md:310`) at 1300, 1400, and 1500 MHz.
2. **`reference/stock/asv-exynos5433.h` (V0 G1) vs `CPUFREQ.md` §3.2 and board dtsi:** **NOT EQUAL.**
   - **ATLAS (A57):** V0 G1 is lower than v8 G1 at every single frequency: `−75,000 µV` (800, 900 MHz), `−50,000 µV` (700, 1700, 1800 MHz), `−37,500 µV` (1000, 1600, 1900 MHz), `−25,000 µV` (1100–1500 MHz; `−62,500 µV` against `cpufreq.dtsi` at 1300–1500 MHz).
   - **APOLLO (A53):** V0 G1 matches v8 G1 only at 800 and 900 MHz; it is lower at 1000 MHz (`−37,500 µV`), 1100–1200 MHz (`−50,000 µV`), and 1300 MHz (`−62,500 µV`), and higher at 400 MHz (`+25,000 µV`) and 500–700 MHz (`+12,500 µV`).
   - **G3D:** 700 MHz is missing from V0; at 160–600 MHz V0 G1 is `+50,000` to `+112,500 µV` above implied stock v8 G1 (`+12,500` to `+75,000 µV` above `gpu.dtsi`).
   - **MIF / INT spot check (`CPUFREQ.md:249-250,521`):** MIF V0 G1 is higher than v8 G1 at 825 MHz (`1050000` vs `1012500`, `+37,500 µV`), 633/667 MHz (`975000` vs `937500`, `+37,500 µV`), and 543 MHz (`950000` vs `875000`, `+75,000 µV`); INT 400 MHz matches (`975000`).

---

## 3. Groups, Versions, and What an SM-T810 Can Plausibly Have

### 3.1 Total Space in Silicon and Stock Code

- **Groups:** 16 groups (`0`–`15`, `MAX_ASV_GROUP = 16`, `asv-exynos5433.h:23`), where `0` is the slowest / highest-voltage silicon and `15` is the fastest / lowest-voltage silicon.
- **Per-domain and per-subgroup independence:** Each of the 6 domains (`EGL`, `KFC`, `G3D`, `MIF`, `INT`, `CAM`) has **3 independent 4-bit subgroup nibbles** plus a **4-bit voltage-lock nibble** (`asv-exynos5433_cal.c:30-38`). Even on a single chip, ATLAS, APOLLO, and G3D can be in different groups, and a single domain's high, mid, and low frequency bands can be in different groups.
- **Table versions:**
  - `reference/stock/asv-exynos5433_cal.c:67` masks 3 bits (`0..7`), supporting only 1 table (`V0`).
  - The tablet's `kernel_universal5433` has **4 internal voltage tables** (`v0`, `v1`, `v2`, `v3`, `gpufreq.dtsi:46-47`) mapped from fused version numbers reaching **at least 8** (`0x33010008` on the reference T810, `CPUFREQ.md:104`, requiring ≥ 4 bits `[3:0]` = `0..15`). Known version-to-table mappings from `reference/project/`: `0–1 → v0`, `2–4 → v1`, `8 → v3`. Mappings for `5–7` and `>= 9` are not documented in `reference/`.
- **Additional per-chip ASV parameters:** ATLAS EMA fields in `0x1000400C`, per-domain/per-level ABB tables, `0x10004010` bit 20, and `0x1000403C` bit 21 (ATLAS max-frequency limit).

### 3.2 What an SM-T810 Can Plausibly Have

Only **one** physical SM-T810 has been inspected (`CPUFREQ.md:104,773`): fused, table version `8`, group `1` on all six domains and all subgroups, lock `0`, EMA `(3, 3)`, `0x10004010` bit 20 = `0`, `0x1000403C` bit 21 = `0`.

Across other production SM-T810 units, the following are plausible:

1. **Any group `0..15`, independently per domain and per subgroup:** Process variation spans the binned range. Most importantly, **a group-0 SM-T810 is slower than the reference tablet (group 1)** and requires *higher* voltages than `exynos5433-gts210wifi-cpufreq.dtsi` and `gpu.dtsi` (typically +12.5 mV per step in V0, potentially more in v3). Conversely, chips in groups `2..15` require lower voltages than group 1.
2. **Non-zero voltage-lock nibbles:** Factory test may fuse a floor voltage (e.g., 875–950 mV on ATLAS, 725–875 mV on APOLLO/G3D) on specific dies.
3. **Table version 8 or adjacent late versions (and possibly earlier stock silicon):** The SM-T810 launched in 2015 after 2014 Exynos 5433 phones; the reference unit already carries version 8 (`v3`). Other production lots could plausibly carry version 8, nearby later versions (e.g., 9+), or earlier versions (e.g., 5–7 or 2–4) if earlier wafer lots were packaged for tablets.
4. **Different EMA or ABB requirements:** Another chip can fuse different EMA values in `0x1000400C` (including `0`, where stock uses `2`, `CPUFREQ.md:787`) or fall in a group whose stock ABB level is not constant `8` on ATLAS / `bypass` on APOLLO across all frequencies.
5. **Hidden hazard in the current installer (`reference/project/installer-golden_asv.sh:17-20`):** `golden_asv()` reads **only `0x1000400C`** (version, fused flag, EMA) and never reads `0x10004000` (ATLAS/APOLLO groups and lock) or `0x10004004` (G3D/MIF groups and lock). A second SM-T810 with table version 8 and EMA `(3, 3)` (`0x1000400C == 0x33010008`) but **group 0** in `0x10004000` currently passes `golden_asv()` with no warning and gets silently undervolted.

---

## 4. Linux Design Options and Recommendation

### 4.1 Hard Safety Invariants (What Must Never Happen)

1. **Never set a voltage below the stock table value for the chip's `(table_version, domain, subgroup, group, lock_voltage)`**, including `CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND` (+25 mV on A57 700–900 MHz) and the project's cold margin (+37.5 mV on A57 > 1.2 GHz and G3D until mainline has cold-state tracking). Undervolting causes silent computation errors (`CPUFREQ.md:304,625,711`, and upstream `SM-T715` also noted eFuse risks on LTE variants).
2. **Never enable clock scaling without a matched regulator supply and OPP table** (`CPUFREQ.md:91-95,195-199`).
3. **Never apply another chip's ABB or EMA register writes blindly**, and never let tight DT `regulator-min/max-microvolt` clamps (`cpufreq.dtsi:193-201`) clip a slower chip's higher max voltage or block a faster chip's lower min voltage.
4. **Never fail open on an unknown table version, unfused chip, unreadable fuse, or non-constant ABB case:** if decoding cannot be proven safe, keep CPUs at sboot's own ASV-programmed 1.2 GHz rails (`CPUFREQ.md:84-87,253-255`).
5. **Never build tables from `reference/stock/asv-exynos5433.h` (V0)** for v8 chips; extract and verify `v0`–`v3`, ABB, EMA, and NEON rules from `kernel_universal5433` first.

### 4.2 Design Options Compared

| Option | Mechanism | Cost | Risk & Limitations |
|---|---|---|---|
| **(a) Installer selects / generates DT overlay** | Installer reads all fuse words (`0x10004000`, `0x10004004`, `0x1000400C`, `0x10004010`, `0x1000403C`) via `devmem` and applies an overlay (updating CPU/GPU `opp-microvolt`, `regulator-min/max-microvolt`, `atlas-asv` ABB/EMA) to `boot.img`'s DTB. | Moderate installer logic; no new kernel driver. | **Pre-built per-group overlays do not scale:** 3 domains × 3 subgroups + lock nibbles + 4 table versions + EMA/ABB gives thousands of combinations, so overlays would have to be *generated* from embedded tables anyway. **Static DT cannot handle dynamic per-frequency ABB or per-voltage EMA** if another group needs them. **Non-portable `boot.img`:** flashing a backup or moving an image to another T810 silently runs the wrong voltages unless initramfs also checks fuses at every boot. Kernel updates outside the installer must re-apply the overlay. |
| **(b) Built-in kernel ASV driver (mainline `exynos-asv` model extended to 5433)** | Built-in `drivers/soc/samsung/exynos5433-asv.c` (or extension of `exynos-asv.c`) maps `CHIPID2` (`0x10004000`, new DT node) at boot before `cpufreq_dt` and `panfrost` modules load. Decodes version, per-domain subgroups, lock floor, EMA, ABB, and limit flags; calls `dev_pm_opp_adjust_voltage()` on A53, A57, and G3D OPPs (with widened BUCK2/3/6 DT bounds, e.g. 0.8–1.35 V); disables OPPs above fused caps; sets ABB/EMA (subsuming `exynos5433-atlas-asv` and `t810-g3d-abb`). Fails closed on unknown version/fuses by disabling non-boot OPPs (leaving 1.2 GHz only) or refusing to register ASV. | Highest upfront effort (~400–700 LOC + verified `v0`–`v3` tables and ABB tables extracted from `kernel_universal5433` + DT node for `chipid2@10004000`). | Runs in kernel on every boot (mitigated by keeping `cpufreq_dt` as a module loaded after the initramfs guard, `CPUFREQ.md:667-669`, plus fail-closed checks). Other groups/versions cannot be silicon-tested on the single group-1 reference tablet, so table accuracy for non-G1/non-v8 chips relies on faithful extraction from `kernel_universal5433`. Cleanly supports independent subgroups, lock floors, portable `boot.img`, and future dynamic ABB/EMA hooks. |
| **(c) Leave reference table; strict fuse gate refuses unknown chips** | Fix `installer-golden_asv.sh` **and** add an initramfs/boot check reading `0x10004000`, `0x10004004`, `0x1000400C`, `0x10004010`, `0x1000403C`. Only allow `cpufreq_dt` + group-1 `atlas-asv` + `gpu.dtsi` when all fuse words match the reference chip. On any other chip, keep `cpufreq_dt` blacklisted (CPUs stay on sboot's own safe 1.2 GHz rails) and use the cross-table G0 envelope `gpufreq.dtsi` (or fixed GPU clock) with no group-1 ABB/EMA override. | Minimal (a few shell lines in installer + initramfs/boot script; zero kernel tables needed). | **Zero undervolt risk on unknown chips.** Trade-off: non-reference T810 units lose CPU scaling (stuck at sboot's 1.2 GHz, no 1.5 GHz bursts, no CPU cooling below 115 °C critical trip under heavy 8-core load, `CPUFREQ.md:977-985`). |

*(Note on a G0-envelope CPU table analogous to `exynos5433-gts210wifi-gpufreq.dtsi`: unsuitable as a primary CPU solution. Across 16 groups, the voltage span is 187.5 mV on A57 1.5 GHz and 212.5 mV on A53 1.2 GHz in V0 (`asv-exynos5433.h:123,148`); running a fast group-12 chip at group-0 + 37.5 mV adds ~40–55% dynamic power plus leakage and still leaves ABB/EMA unresolved.)*

### 4.3 Recommendation

**Two-step plan: implement (c) immediately, then build (b) once `kernel_universal5433`'s tables are extracted.**

1. **Immediate (Option c):** Patch `installer-golden_asv.sh` and add a matching initramfs/early-boot guard to check **all five fuse words** (`0x10004000`, `0x10004004`, `0x1000400C`, `0x10004010`, `0x1000403C`) and **block** `cpufreq_dt` / group-1 `atlas-asv` / group-1 `gpu.dtsi` on any non-matching chip. Today `golden_asv()` only checks `0x1000400C` and only warns, which actively exposes a group-0 v8 tablet to silent undervolting. Because sboot sets safe 1.2 GHz rails for any chip, blocking DVFS on unrecognized silicon is immediately safe and costs almost nothing.
2. **Target architecture (Option b):** Once the complete `v0`–`v3` voltage tables, ABB tables, EMA rules, and NEON workaround are imported from `kernel_universal5433` (and checked against the reference tablet's boot log), implement a built-in `exynos5433-asv` kernel driver modeled on mainline's `drivers/soc/samsung/exynos-asv.c`. Option (b) handles independent per-domain/per-subgroup nibbles, lock floors, EMA, and ABB in one place, keeps `boot.img` portable across tablets, and fails closed to sboot's 1.2 GHz state for any unknown version or non-constant ABB profile. Option (a) is rejected because static overlays cannot handle the domain×subgroup combinatorial space or dynamic ABB/EMA and create non-portable images.

---

## 5. Test Plan (Reference Chip Only: Table v8, Group 1)

All on-device tests follow `CPUFREQ.md` §8.3–8.4: test kernel in `RECOVERY`, `t810.persist=0` (read-only image mode, persistent root untouched), `t810.modblacklist=cpufreq_dt`, `t810.returnafter=5400`, battery ≥ 50% on USB, `panic_on_rcu_stall=1`, `softlockup_panic=1`, `hung_task_panic=1`, rescue restored to `RECOVERY` afterward (no cellular modem on `SM-T810`).

### 5.1 Host-Side Unit Tests (No Hardware)

Extract the pure fuse-decode and table-lookup logic so it compiles on the host (or via KUnit) and verify:

1. **Reference vector exact match:** Feed the reference tablet's exact fuse words (`0x10004000` group nibbles `1` / lock `0`, `0x10004004` G3D `1` / lock `0`, `0x1000400C = 0x33010008`, `0x10004010` bit 20 = `0`, `0x1000403C` bit 21 = `0`). Assert bit-for-bit equality with `CPUFREQ.md` §3.2 (and with `cpufreq.dtsi` / `gpu.dtsi` after applying the +37.5 mV margin), A57 ABB = `8`, A53 ABB = bypass, EMA = `3`.
2. **Asymmetric subgroups:** Feed different groups in `subgrp 0`, `subgrp 1`, `subgrp 2` (e.g., `G0 / G4 / G8`) and verify each frequency band picks its own nibble across the exact `L8`/`L13` (CPU) and G3D boundaries.
3. **Lock-voltage floor:** Feed non-zero lock nibbles (`1..4` on EGL → `875..950 mV`; `1..7` on KFC/G3D → `725..875 mV`) and assert `max(table_volt, lock_volt)` is applied (specifically guarding against the 10× base typo in `reference/stock/asv-exynos5433_cal.c:198,200`).
4. **Workarounds and caps:** Verify NEON workaround adds `+25,000 µV` on A57 700–900 MHz; `0x1000403C` bit 21 disables restricted A57 OPPs; versions `0–1` cap G3D at 550 MHz.
5. **Fail-closed vectors:** Feed unknown table version (e.g., `15`), unfused chip, `0x00000000`, `0xFFFFFFFF`, and non-constant ABB case; assert the decoder returns an error and refuses OPP updates.
6. **Table invariants:** Across every `(version, domain, group, freq)`, assert: value is a multiple of `6,250 µV`, within S2MPS13 hardware ceiling (`≤ 1,350,000 µV` CPU, `≤ 1,200,000 µV` GPU), monotonically non-increasing from `G0` to `G15`, and ≥ stock table value.

### 5.2 On-Device Tests on the Reference Tablet (Group 1)

1. **T1 — Fuse read and logging (read-only):** Boot test kernel with `cpufreq_dt` blacklisted. Confirm `exynos5433-asv` probes without bus fault, logs all five fuse words matching `cpufreq.sh precheck`, decodes version 8 / group 1 / EMA 3 / ABB 8, and does not alter live rails while `cpufreq_dt` is unloaded.
2. **T2 — Group-1 regression check:** Inspect `/sys/kernel/debug/opp/` (or driver log) and confirm every A53, A57, and G3D OPP voltage matches daily kernel `#8` (`cpufreq.dtsi` and `gpu.dtsi`) exactly, and `0x105C0780 = 0x80000088`, `0x105C0784 = 0x0`, `0x11810330 = 0x00310310`. Run `modprobe cpufreq_dt` and execute `cpufreq.sh` stages 1a/1b/1c (steps + 50 ms storm with SHA-256, AES-CTR NEON/int, H.264 hash checks) on both A53 and A57, verifying zero hash errors and exact rail readback.
3. **T3 — Safe-direction synthetic group 0 test (test-kernel-only cmdline override, never in daily builds):** Override the decoded group to **group 0** (strictly *higher* voltages than group 1, bounded ≤ 1.35 V CPU / ≤ 1.20 V GPU) — **never simulate groups 2–15 on group-1 silicon**, as that would undervolt the reference chip. Verify:
   - OPP table voltages in sysfs/debugfs shift up to group 0's exact values;
   - BUCK2, BUCK3, and BUCK6 regmap readbacks actually move to group 0's voltages (proving widened `regulator-max-microvolt` and `dev_pm_opp_adjust_voltage()` work end-to-end);
   - Stepping and short storm pass with zero hash errors and temperatures within the 85 °C test rule.
4. **T4 — Safe-direction subgroup and lock-voltage test:** Using the same test-only override, set `subgrp 2` to group 0 while keeping `subgrp 1` at group 1, and in a second boot set a `lockvalue` floor above group 1's lowest OPP (e.g., 950 mV on A53). Verify only the targeted OPPs rise on the real PMIC rails.
5. **T5 — Fail-closed refusal test:** Inject an unknown table version (`ver=15`) and an unfused flag via the test-only override. Verify the driver logs a refusal, refuses to modify OPPs or expose unsafe DVFS levels, leaves `BUCK2 = 1.0625 V` and `BUCK3 = 1.1625 V` untouched at sboot's 1.2 GHz state, and boots cleanly. Also verify the updated `installer-golden_asv.sh` rejects mismatched `0x10004000` even when `0x1000400C == 0x33010008`.
6. **T6 — Hotplug and suspend/resume retention:** Run `hotplug-a57.sh` (`CPUFREQ.md:1108-1120`) and a suspend/resume cycle on T2; verify ABB (`0x105C0780`) and EMA (`0x11810330`) retain their programmed values.

### 5.3 What This Test Plan Proves — and Does Not Prove — for Other Chips

| Proves | Does **not** prove for other chips |
|---|---|
| MMIO reads of `0x10004000`–`0x1000403C` work safely under mainline Linux without bus faults. | Electrical stability of **groups 2–15** at their lower voltages (cannot be run safely on a group-1 die). |
| Fuse decoding, subgroup boundaries, lock floor, NEON workaround, cold margin, and fail-closed refusal work as designed. | Whether Samsung's SM-T810 stock binary matches `kernel_universal5433` for **any version or group other than v8 group 1** (only v8 group 1 has an on-device SM-T810 stock boot log). |
| `dev_pm_opp_adjust_voltage()` and widened PMIC regulator limits genuinely drive BUCK2/BUCK3/BUCK6 to non-G1 voltages (upward, via synthetic G0). | Thermal and power-budget behavior of a real group-0 die (which has its own silicon leakage and higher voltages at every level). |
| Unknown versions and mismatched `0x10004000` / `0x10004004` / `0x1000400C` words fail safely without undervolting. | **Dynamic per-frequency ABB or per-voltage EMA switching** if another group/version does not keep ABB/EMA constant across OPPs as group 1 does. |
| A57 ABB and EMA survive cluster hotplug and suspend/resume on group 1. | Real-world fuse layouts on other T810 lots (e.g., whether `0x10004010` bit 20, `0x1000403C` bit 21, unfused IDS chips, or table versions other than 8 occur in the field). |

---

## Round 2: Samsung ASV Tables (`v0`–`v3`), Version 8 Decode, and Guard Design

This round uses Samsung's Exynos 5433 ASV sources in `reference/stock-samsung/SM-N915/` (Galaxy Note Edge) and `reference/stock-samsung/SpaceLemon-N910H-Kernel/` (Galaxy Note 4 Exynos) to resolve which table set fused version `8` selects, extract the full 16-group `v3` tables with ABB, diff the two Samsung copies, and specify an implementable installer/boot guard.

---

### R2.1 Which Version Is "8"?

**Answer in one line:** In Samsung's `asv-exynos5433_cal.c`, fused table version `8` (`0x1000400C & 0xF == 8`) maps to table **`v3`** (`6 <= ver <= 8`), whose group-1 column matches the reference SM-T810's logged stock voltages **exactly (0 µV error)** across every domain once `CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND` (+25,000 µV on ATLAS 700–900 MHz) is applied: **13/13** on ATLAS, **10/10** on APOLLO, **8/8** on G3D, **4/4** on MIF, and **1/1** on INT, plus exact ABB and EMA matches.

#### R2.1.1 How Samsung's `asv-exynos5433_cal.c` / `asv-exynos5433.c` Decode Version and Groups

All line numbers below refer to `reference/stock-samsung/SM-N915/asv-exynos5433_cal.c` (identical in `SpaceLemon-N910H-Kernel/asv-exynos5433_cal.c` except the +8 lines of `CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND` at `:346-352`, which shift subsequent functions down by 8 lines).

1. **Table version and table-set mapping (`cal_get_table_ver`, `:103-108`; `cal_get_volt`, `:298-337`; `cal_get_freq`, `:360-392`; `cal_get_abb`, `:414-446`):**
   - Reads **4 bits**: `ver = __raw_readl(CHIPID_ASV_TBL_BASE + 0x000C) & 0xF` (bits `[3:0]` of `0x1000400C`, fixing the 3-bit `& 0x7` truncation in Meizu `reference/stock/`).
   - Remaps fused `ver` to the four table sets in `asv-exynos5433.h`:

     | Fused `ver` (`0x1000400C[3:0]`) | Selected table set | Voltage tables | ABB tables | Behavior if out of range |
     |---|---|---|---|---|
     | `0` | **`v0`** | `volt_table_*_v0` | `abb_table_*_v0` (all `ABB_BYPASS`) | — |
     | `1, 2, 3, 4` (`ver <= 4`) | **`v1`** | `volt_table_*_v1` | `abb_table_*_v1` (all `ABB_BYPASS`) | *(Corrects Round 1 §1.3/§2.1: in CAL itself `ver == 1` selects `v1`, not `v0`; `gpufreq.dtsi:126` only meant Mali caps G3D at 550 MHz for `ver 0–1`.)* |
     | `5` | **`v2`** | `volt_table_*_v2` | `abb_table_*_v2` (EGL ≤ 1900 MHz, G3D, MIF, INT = `0x8`; KFC = `ABB_BYPASS`) | — |
     | `6, 7, 8` (`ver <= 8`) | **`v3`** (`/* V111 */`) | `volt_table_*_v3` | `abb_table_*_v3` (EGL ≤ 1900 MHz, G3D, MIF ≤ 667 MHz, INT = `0x8`; MIF 825 MHz = `0x0`; KFC = `ABB_BYPASS`) | — |
     | `9..15` (`ver > 8`) | **None (`p_table = NULL`)** | `cal_get_volt()` returns `0`; `exynos5_set_asv_info()` (`asv-exynos5433.c:223-226`) logs an error and substitutes `max_volt_value` (`ARM`/`KFC` = 1.35 V, `G3D` = 1.1625/1.1875 V, `MIF` = 0.975 V, `INT` = 1.0 V). | `cal_get_abb()` returns **`0`** (`ABB_X060`, **not** `ABB_BYPASS`). | **Unmapped — must fail closed.** |

2. **Fused speed-group flag, EMA, fused ABB, and max-limit flag (`cal_init`, `:130-148`; `cal_get_fs_abb`, `:110-115`; `is_max_limit_sample`, `:510-516`):**
   - `group_fused = GetBits(0x1000400C, 16, 0x1)` (bit `16`, **not** `PKG_ID` bit 3 as in Meizu `reference/stock/`).
   - `dynimic_ema_egl1 = GetBits(0x1000400C, 24, 0x7)` (bits `[26:24]`, ATLAS EMA when `setvolt > 900000` µV; also gates `cal_use_dynimic_ema(EGL)` at `:489-495`).
   - `dynimic_ema_egl2 = GetBits(0x1000400C, 28, 0x7)` (bits `[30:28]`, ATLAS EMA when `setvolt <= 900000` µV). In `cal_set_ema()` (`:497-508`), a selected value of `0` defaults to `2`, then writes `(value << 20 | value << 8)` into `SYSREG_EGL_BASE + 0x330` (`0x11810330`, bits `[22:20]` and `[10:8]`).
   - `is_fs_abb = GetBits(0x10004010, 20, 0x1)` (bit `20`). When `1`, `cal_get_abb()` (`:448-466`) bypasses `abb_table_*` and reads 4-bit per-domain ABB values directly from `0x10004010`: EGL `[3:0]`, KFC `[7:4]`, G3D `[11:8]`, MIF `[15:12]`, INT `[19:16]`.
   - `is_max_limit_sample()`: `readl(0x1000403C) & 0x00200000` (bit `21`).

3. **Group decoding and remapping (`base_add_arr`, `:30-38`; `cal_get_match_subgrp`, `:218-252`; `cal_get_asv_grp`, `:270-283`; `cal_get_ids_group`, `:186-216`):**
   - **When `group_fused == 1` (fused speed group):** No group remapping. `cal_get_asv_grp(id, level)` picks `subgrp ∈ {0, 1, 2}` from `level`, reads the 4-bit nibble `0..15` directly from `base_add_arr[id][0]` at bit shift `base_add_arr[id][1 + subgrp]`, and indexes `p_table[asvgrp + 1]`:
     - `0x10004000`: EGL subgrp 0 `[3:0]` (`<= L8`, ≥ 1700 MHz), subgrp 1 `[7:4]` (`L9..L13`, 1600–1200 MHz), subgrp 2 `[11:8]` (`>= L14`, ≤ 1100 MHz), lock `[15:12]`; KFC subgrp 0 `[19:16]` (`<= L8`, ≥ 1200 MHz), subgrp 1 `[23:20]` (`L9..L13`, 1100–700 MHz), subgrp 2 `[27:24]` (`>= L14`, ≤ 600 MHz), lock `[31:28]`.
     - `0x10004004`: G3D subgrp 0 `[3:0]` (`<= L5`, ≥ 500 MHz in SM-N915), subgrp 1 `[7:4]` (`L6..L7`, 420–350 MHz in SM-N915), subgrp 2 `[11:8]` (`>= L8`, ≤ 266 MHz in SM-N915), lock `[15:12]`; MIF subgrp 0 `[19:16]` (`<= L0`, 825 MHz), subgrp 1 `[23:20]` (`L1..L2`, 667–543 MHz), subgrp 2 `[27:24]` (`>= L3`, ≤ 413 MHz), lock `[31:28]`.
     - `0x10004008`: INT subgrp 0 `[3:0]` (`<= L0`), subgrp 1 `[7:4]` (`L1..L3`), subgrp 2 `[11:8]` (`>= L4`), lock `[15:12]`; CAM subgrp 0 `[19:16]` (`<= L3`), subgrp 1 `[23:20]` (`L4`), subgrp 2 `[27:24]` (`>= L5`), lock `[31:28]`.
   - **When `group_fused == 0` (unfused IDS fallback):** Uses `cal_get_ids_group()` against `ids_table_v0` (`1, 24, 30, 36, 43, 51, 61, 72, 84, 97, 110, 127, 144, 162, 168, 999`) using `egl_ids` from OTP bank 3, else `CHIPID_ABB_TBL_BASE & 0xFF` (if `0x1000403C[31:28] == 0`), else `0x10004030 & 0xFF` (`:117-128`). Remapping applies only in this unfused path: `ver == 0` forces group `0`; `ver == 1 && (readl(0x10004000) & 1)` shifts `group < 4 → 1` and `group >= 4 → group - 3` (`:204-213`).
   - **Lock voltage (`cal_get_lock_volt`, `:255-268`):** Reads the domain's 4-bit lock nibble (`bits [15:12]` or `[31:28]`). Note: Samsung's own `asv-exynos5433_cal.c` **still contains the 10× base typo** (`85000 + lockvalue * 25000` for EGL, `70000 + lockvalue * 25000` for others, capped at 460 mV so `if (lock_volt > volt)` never triggers).
   - **NEON workaround (`SpaceLemon-N910H-Kernel/asv-exynos5433_cal.c:346-352`):** Under `CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND`, adds `+25,000 µV` to `SYSC_DVFS_EGL` at `SYSC_DVFS_L16..SYSC_DVFS_L18` (900, 800, 700 MHz).

#### R2.1.2 Decode of the Reference Chip's Fuse Word `0x33010008` and Sboot Prints

Applying Samsung's decoder to the reference SM-T810 (`CPUFREQ.md:104,234,755,773`):

- **`0x1000400C = 0x33010008`:**
  - `[3:0] = 0x8` (**8**) → `cal_get_table_ver() = 8` → **`v3`** (`6 <= ver <= 8`).
  - `[16] = 1` (`0x00010000`) → `group_fused = 1` → per-domain/per-subgroup fused speed groups enabled (matching sboot `pmic_asv_init` and stock kernel's `"ASV: Use Speed Group"`).
  - `[26:24] = 3` (`0x03000000`) → `dynimic_ema_egl1 = 3` (A57 EMA for `> 900 mV` → `0x11810330` becomes `0x00310310`).
  - `[30:28] = 3` (`0x30000000`) → `dynimic_ema_egl2 = 3` (A57 EMA for `<= 900 mV` → also `3`, so EMA is constant `3` at every voltage).
  - All remaining bits (`[15:4]`, `[23:17]`, `27`, `31`) = `0`.
- **Sboot prints (`CPUFREQ.md:104`) and P1 readback (`CPUFREQ.md:755,773`):**
  - Sboot `pmic_asv_init` reports table version `8`, group `1` across ATLAS, APOLLO, G3D, MIF, INT, and CAM0 (67 identical boots), and P1 confirmed group nibbles `1` on `0x10004000` (EGL/KFC) and `0x10004004` (G3D), with lock nibbles `0` → `0x10004000 = 0x01110111` (all EGL/KFC subgroups `1`, locks `0`) and `0x10004004[15:0] = 0x0111` (all G3D subgroups `1`, lock `0`).
  - `0x10004010` bit `20 = 0` (`is_fs_abb = 0`) → uses `abb_table_*_v3`: EGL `0x8` (`0x80000088`) at ≤ 1900 MHz, KFC `ABB_BYPASS` (`0`), G3D `0x8` (`0x80000088`) — matching `CPUFREQ.md:107,232-233`.
  - `0x1000403C` bit `21 = 0` (`is_max_limit_sample() = 0`) → no ATLAS frequency limit.

#### R2.1.3 Reference Chip Logged Voltages vs. Group 1 of `v0`–`v3`

All values in µV; `Δ = table_G1 − logged_stock`.

**ATLAS / EGL (Cortex-A57, `CPUFREQ.md:267-279`):**

| MHz | Logged T810 (`CPUFREQ.md`) | `v0` G1 (Δ) | `v1` G1 (Δ) | `v2` G1 (Δ) | `v3` G1 (Δ) | `v3` G1 + NEON (Δ) |
|---:|---:|---:|---:|---:|---:|---:|
| 1900 | 1300000 | 1262500 (−37500) | 1287500 (−12500) | 1287500 (−12500) | 1300000 (0) | **1300000 (0)** |
| 1800 | 1262500 | 1212500 (−50000) | 1250000 (−12500) | 1250000 (−12500) | 1262500 (0) | **1262500 (0)** |
| 1700 | 1225000 | 1175000 (−50000) | 1212500 (−12500) | 1212500 (−12500) | 1225000 (0) | **1225000 (0)** |
| 1600 | 1175000 | 1137500 (−37500) | 1175000 (0) | 1175000 (0) | 1175000 (0) | **1175000 (0)** |
| 1500 | 1137500 | 1112500 (−25000) | 1137500 (0) | 1137500 (0) | 1137500 (0) | **1137500 (0)** |
| 1400 | 1112500 | 1087500 (−25000) | 1112500 (0) | 1112500 (0) | 1112500 (0) | **1112500 (0)** |
| 1300 | 1087500 | 1062500 (−25000) | 1087500 (0) | 1087500 (0) | 1087500 (0) | **1087500 (0)** |
| 1200 | 1062500 | 1037500 (−25000) | 1062500 (0) | 1062500 (0) | 1062500 (0) | **1062500 (0)** |
| 1100 | 1037500 | 1012500 (−25000) | 1037500 (0) | 1037500 (0) | 1037500 (0) | **1037500 (0)** |
| 1000 | 1012500 | 975000 (−37500) | 1012500 (0) | 1012500 (0) | 1012500 (0) | **1012500 (0)** |
| 900 | 1012500 | 937500 (−75000) | 987500 (−25000) | 987500 (−25000) | 987500 (−25000) | **1012500 (0)** |
| 800 | 987500 | 912500 (−75000) | 962500 (−25000) | 962500 (−25000) | 962500 (−25000) | **987500 (0)** |
| 700 | 962500 | 912500 (−50000) | 937500 (−25000) | 937500 (−25000) | 937500 (−25000) | **962500 (0)** |

- **`v0` G1:** 0/13 exact (−25,000 to −75,000 µV).
- **`v1` / `v2` G1:** 7/13 exact (1000–1600 MHz); −12,500 µV at 1700–1900 MHz and −25,000 µV at 700–900 MHz (even with NEON +25 mV, still −12,500 µV at 1700–1900 MHz).
- **`v3` G1:** 10/13 exact raw (1000–1900 MHz), −25,000 µV at 700–900 MHz; **13/13 exact (0 µV)** with `CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND`.

**APOLLO / KFC (Cortex-A53, `CPUFREQ.md:273-282`):**

| MHz | Logged T810 (`CPUFREQ.md`) | `v0` G1 (Δ) | `v1` G1 (Δ) | `v2` G1 (Δ) | `v3` G1 (Δ) |
|---:|---:|---:|---:|---:|---:|
| 1300 | 1212500 | 1150000 (−62500) | 1212500 (0) | 1212500 (0) | **1212500 (0)** |
| 1200 | 1162500 | 1112500 (−50000) | 1162500 (0) | 1162500 (0) | **1162500 (0)** |
| 1100 | 1125000 | 1075000 (−50000) | 1125000 (0) | 1125000 (0) | **1125000 (0)** |
| 1000 | 1087500 | 1050000 (−37500) | 1087500 (0) | 1087500 (0) | **1087500 (0)** |
| 900 | 1025000 | 1025000 (0) | 1050000 (+25000) | 1050000 (+25000) | **1025000 (0)** |
| 800 | 1000000 | 1000000 (0) | 1025000 (+25000) | 1025000 (+25000) | **1000000 (0)** |
| 700 | 962500 | 975000 (+12500) | 987500 (+25000) | 987500 (+25000) | **962500 (0)** |
| 600 | 937500 | 950000 (+12500) | 962500 (+25000) | 962500 (+25000) | **937500 (0)** |
| 500 | 912500 | 925000 (+12500) | 937500 (+25000) | 937500 (+25000) | **912500 (0)** |
| 400 | 875000 | 900000 (+25000) | 900000 (+25000) | 900000 (+25000) | **875000 (0)** |

- **`v0` G1:** 2/10 exact (−62,500 to +25,000 µV).
- **`v1` / `v2` G1:** 4/10 exact (1000–1300 MHz); +25,000 µV at 400–900 MHz.
- **`v3` G1:** **10/10 exact (0 µV)**.

**G3D (Mali-T760, `exynos5433-gts210wifi-gpu.dtsi:73-126` minus 37,500 µV cold margin; 420 MHz = 937,500 µV directly logged in `CPUFREQ.md:251`):**

| MHz | Stock T810 (`gpu.dtsi` − 37.5 mV) | `v0` G1 (Δ) | `v1` G1 (Δ) | `v2` G1 (Δ) | `v3` G1 (Δ) |
|---:|---:|---:|---:|---:|---:|
| 700 | 1137500 | 1112500 (−25000) | 1150000 (+12500) | 1125000 (−12500) | **1137500 (0)** |
| 600 | 1037500 | 1087500 (+50000) | 1062500 (+25000) | 1037500 (0) | **1037500 (0)** |
| 550 | 987500 | 1062500 (+75000) | 1012500 (+25000) | 987500 (0) | **987500 (0)** |
| 500 | 962500 | 1037500 (+75000) | 975000 (+12500) | 950000 (−12500) | **962500 (0)** |
| 420 | 937500 *(logged `:251`)* | 1012500 (+75000) | 950000 (+12500) | 937500 (0) | **937500 (0)** |
| 350 | 912500 | 987500 (+75000) | 925000 (+12500) | 912500 (0) | **912500 (0)** |
| 266 | 887500 | 987500 (+100000) | 900000 (+12500) | 887500 (0) | **887500 (0)** |
| 160 | 875000 | 987500 (+112500) | 875000 (0) | 875000 (0) | **875000 (0)** |

- **`v0` G1:** 0/8 exact (−25,000 to +112,500 µV).
- **`v1` G1:** 1/8 exact (160 MHz); +12,500 to +25,000 µV at 266–700 MHz.
- **`v2` G1:** 6/8 exact; −12,500 µV at 500 and 700 MHz.
- **`v3` G1:** **8/8 exact (0 µV)**.

**Additional cross-check (MIF & INT, `CPUFREQ.md:249-250,521,610`):** MIF `v3` G1 matches **4/4** logged points (`825 MHz = 1012500`, `667 MHz = 937500`, `543 MHz = 875000`, `78 MHz = 812500`; `v0`/`v1`/`v2` miss 825 MHz by `+37.5` / `−50` / `−25` mV), and INT `v3` G1 matches `400 MHz = 975000`.

---

### R2.2 Complete `v3` Tables for Every Group (G0–G15) at the Board's Frequencies

Source: `reference/stock-samsung/SM-N915/asv-exynos5433.h` (verified 100% identical at all board frequencies to `reference/stock-samsung/SpaceLemon-N910H-Kernel/asv-exynos5433.h`). Voltages are in µV (all exact multiples of S2MPS13's 6,250 µV step). PMU ABB encoding (`cal_set_abb`, `:476-487`): `0x8` (`ABB_X100`) writes `(1<<31)|(1<<7)|0x8 = 0x80000088`; `ABB_BYPASS` (255) writes `0x00000000`. Every ABB value below is **constant across all 16 groups `G0–G15`** (assuming `0x10004010[20] == 0`).

#### R2.2.1 ATLAS (Cortex-A57 / EGL) — `volt_table_egl_v3` & `abb_table_egl_v3`

Board frequencies (`reference/project/exynos5433-gts210wifi-cpufreq.dtsi:106-147`): 800–1500 MHz (PMU ABB register `0x105C0780`). Both the raw `volt_table_egl_v3` rows (`:708-715`) and the effective SM-T810 stock `(+NEON)` rows (`+25,000 µV` at L16/L17 = 900/800 MHz) are shown. Board `cpufreq.dtsi` further adds `+37,500 µV` cold margin at 1300–1500 MHz.

| MHz | Lvl | Subgrp | ABB (all G0–G15) | G0 | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 | G13 | G14 | G15 |
|---:|---:|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1500 | L10 | 1 | `0x8` (`0x80000088`) | 1150000 | 1137500 | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 |
| 1400 | L11 | 1 | `0x8` (`0x80000088`) | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 |
| 1300 | L12 | 1 | `0x8` (`0x80000088`) | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 |
| 1200 | L13 | 1 | `0x8` (`0x80000088`) | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 900000 |
| 1100 | L14 | 2 | `0x8` (`0x80000088`) | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 900000 | 900000 | 900000 |
| 1000 | L15 | 2 | `0x8` (`0x80000088`) | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 |
| 900 | L16 | 2 | `0x8` (`0x80000088`) | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 |
| 900 *(+NEON)* | L16 | 2 | `0x8` (`0x80000088`) | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 925000 | 925000 | 925000 | 925000 | 925000 | 925000 | 925000 |
| 800 | L17 | 2 | `0x8` (`0x80000088`) | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 | 900000 |
| 800 *(+NEON)* | L17 | 2 | `0x8` (`0x80000088`) | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 925000 | 925000 | 925000 | 925000 | 925000 | 925000 | 925000 | 925000 | 925000 |

#### R2.2.2 APOLLO (Cortex-A53 / KFC) — `volt_table_kfc_v3` & `abb_table_kfc_v3`

Board frequencies (`reference/project/exynos5433-gts210wifi-cpufreq.dtsi:59-99`): 400–1200 MHz excluding 700 MHz (PMU ABB register `0x105C0784`; `asv-exynos5433.h:734-742`).

| MHz | Lvl | Subgrp | ABB (all G0–G15) | G0 | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 | G13 | G14 | G15 |
|---:|---:|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1200 | L8 | 0 | `BYPASS` (`0x0`) | 1175000 | 1162500 | 1150000 | 1137500 | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1062500 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 |
| 1100 | L9 | 1 | `BYPASS` (`0x0`) | 1137500 | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1025000 | 1025000 | 1012500 | 1000000 | 987500 | 975000 |
| 1000 | L10 | 1 | `BYPASS` (`0x0`) | 1100000 | 1087500 | 1075000 | 1062500 | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 987500 | 987500 | 975000 | 962500 | 950000 | 937500 |
| 900 | L11 | 1 | `BYPASS` (`0x0`) | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 950000 | 937500 | 937500 | 950000 | 937500 | 925000 | 912500 | 900000 |
| 800 | L12 | 1 | `BYPASS` (`0x0`) | 1012500 | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 925000 | 912500 | 912500 | 925000 | 912500 | 900000 | 887500 | 875000 |
| 600 | L14 | 2 | `BYPASS` (`0x0`) | 950000 | 937500 | 925000 | 912500 | 900000 | 887500 | 875000 | 862500 | 862500 | 850000 | 850000 | 862500 | 850000 | 837500 | 825000 | 812500 |
| 500 | L15 | 2 | `BYPASS` (`0x0`) | 925000 | 912500 | 900000 | 887500 | 875000 | 862500 | 850000 | 837500 | 837500 | 825000 | 825000 | 837500 | 825000 | 812500 | 800000 | 787500 |
| 400 | L16 | 2 | `BYPASS` (`0x0`) | 887500 | 875000 | 862500 | 850000 | 837500 | 825000 | 812500 | 800000 | 800000 | 787500 | 787500 | 800000 | 787500 | 775000 | 762500 | 750000 |

*Quirk in Samsung's `volt_table_kfc_v3` (present verbatim in both N915 and N910H):* at 400–900 MHz (and 300 MHz), **`G11` steps up by +12,500 µV relative to `G10`** (and equals `G8`). A similar `+12,500 µV` step appears at `G11 → G12` in `volt_table_mif_v3` at ≤ 667 MHz. Host unit test 6 from Round 1 §5.1 ("monotonically non-increasing from `G0` to `G15`") therefore does not hold for `kfc_v3` / `mif_v3`; nonetheless, `G11` remains 75,000–100,000 µV below `G1` at every frequency.

#### R2.2.3 G3D (Mali-T760 GPU) — `volt_table_g3d_v3` & `abb_table_g3d_v3`

Board frequencies (`reference/project/exynos5433-gts210wifi-gpu.dtsi:88-126` and `exynos5433-gts210wifi-gpufreq.dtsi:87-134`): 160–700 MHz (PMU ABB register `0x105C0790`; `asv-exynos5433.h:750-758`). Level indices and subgroups follow `SM-N915` (see R2.3 for the 1-row shift in `SpaceLemon-N910H-Kernel`). Board `gpu.dtsi` adds `+37,500 µV` cold margin across all 8 rows.

| MHz | Lvl | Subgrp | ABB (all G0–G15) | G0 | G1 | G2 | G3 | G4 | G5 | G6 | G7 | G8 | G9 | G10 | G11 | G12 | G13 | G14 | G15 |
|---:|---:|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 700 | L1 | 0 | `0x8` (`0x80000088`) | 1150000 | 1137500 | 1125000 | 1112500 | 1100000 | 1087500 | 1075000 | 1062500 | 1062500 | 1050000 | 1050000 | 1050000 | 1037500 | 1025000 | 1025000 | 1012500 |
| 600 | L3 | 0 | `0x8` (`0x80000088`) | 1050000 | 1037500 | 1025000 | 1012500 | 1000000 | 987500 | 975000 | 975000 | 975000 | 962500 | 962500 | 962500 | 950000 | 937500 | 937500 | 925000 |
| 550 | L4 | 0 | `0x8` (`0x80000088`) | 1000000 | 987500 | 975000 | 962500 | 950000 | 937500 | 925000 | 925000 | 925000 | 912500 | 912500 | 912500 | 900000 | 887500 | 887500 | 875000 |
| 500 | L5 | 0 | `0x8` (`0x80000088`) | 975000 | 962500 | 950000 | 937500 | 925000 | 912500 | 900000 | 887500 | 887500 | 875000 | 875000 | 875000 | 862500 | 850000 | 850000 | 837500 |
| 420 | L6 | 1 | `0x8` (`0x80000088`) | 950000 | 937500 | 925000 | 912500 | 900000 | 887500 | 875000 | 862500 | 850000 | 837500 | 837500 | 837500 | 825000 | 812500 | 812500 | 800000 |
| 350 | L7 | 1 | `0x8` (`0x80000088`) | 925000 | 912500 | 900000 | 887500 | 875000 | 862500 | 850000 | 837500 | 825000 | 812500 | 812500 | 812500 | 800000 | 787500 | 787500 | 775000 |
| 266 | L8 | 2 | `0x8` (`0x80000088`) | 900000 | 887500 | 875000 | 862500 | 850000 | 837500 | 825000 | 812500 | 806250 | 800000 | 793750 | 787500 | 775000 | 775000 | 775000 | 762500 |
| 160 | L9 | 2 | `0x8` (`0x80000088`) | 887500 | 875000 | 862500 | 850000 | 837500 | 825000 | 812500 | 800000 | 787500 | 775000 | 775000 | 775000 | 762500 | 750000 | 750000 | 737500 |

---

### R2.3 Comparison of `SpaceLemon-N910H-Kernel` vs. `SM-N915`

**Short answer:** They agree **100% on every voltage value at every shared frequency across all four versions (`v0`–`v3`) and all six domains** (EGL, KFC, G3D, MIF, INT, CAM), and on `ids_table_v0` and `asv-exynos.h`. Every difference is listed below:

| File | `SpaceLemon-N910H-Kernel` (custom Note 4 kernel) | `SM-N915` (stock Note Edge) | Relevance to SM-T810 |
|---|---|---|---|
| `asv-exynos.h` | Identical | Identical | None |
| `asv-exynos5433_cal.c` | `:346-352` includes `#if defined(CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND)` adding **+25,000 µV** to EGL at `L16..L18` (900, 800, 700 MHz). | Omits the NEON workaround block. | **Critical:** SM-T810's stock boot logs (`CPUFREQ.md:277-279,290-293`) confirm the NEON workaround **is enabled**, matching N910H (and `kernel_universal5433`'s exact line numbers `cal.c:346-352`, `518-524`). |
| `asv-exynos5433.c` | `:39` `#define G3D_MAX_VOLT (1187500)` | `:39` `#define G3D_MAX_VOLT (1162500)` | `gpufreq.dtsi:66` cites `kernel_universal5433` `asv-exynos5433.c:39` = `1162500`, matching **SM-N915**. (Fallback-only constant, used when `cal_get_volt()` returns `0`.) |
| `asv-exynos5433.h` — G3D extra rows & label | `SYSC_DVFS_END_LVL_G3D = SYSC_DVFS_L12`. Prepends `{800, 1187500, ...}` to all 8 G3D tables (`abb`/`volt` `v0`–`v3`); appends `{100, ...}` to `v0`–`v2` (both copies have `{100}` in `v3`); labels the 650 MHz row `667` (identical voltages). | `SYSC_DVFS_END_LVL_G3D = SYSC_DVFS_L11`. No `800` MHz row; no `100` MHz row in `v0`–`v2`; labels the row `650` MHz. | `gpufreq.dtsi:46-47` and `CPUFREQ.md:291` line citations match **SM-N915**'s row count (no 800 MHz OC row). Note a bug in N910H's OC mod: prepending `{800}` at L0 shifts every G3D index down by 1 without updating `cal_get_match_subgrp()`'s `L5`/`L7` thresholds (`:232-233`), misclassifying 500 MHz as `subgrp 1` and 350 MHz as `subgrp 2` instead of SM-N915's `>= 500 / 420–350 / <= 266`. |
| `asv-exynos5433.h` — EGL ABB at 2000–2100 MHz | `abb_table_egl_v2` and `_v3` set `0x8` at 2100 and 2000 MHz (likely for A57 overclocking). | `abb_table_egl_v2` and `_v3` set `ABB_BYPASS` at 2100 and 2000 MHz (`0x8` at ≤ 1900 MHz). | Matches `CPUFREQ.md:107` ("8 on the A57 at every level up to 1.9 GHz") on **SM-N915**. Unused on SM-T810 (stock max 1900 MHz, board max 1500 MHz). |

*(Shared upstream bug in both copies: `abb_table_{kfc,g3d,mif,int}_v2` and `_v3` are declared with first dimension `[SYSC_DVFS_END_LVL_EGL+1]` instead of their own domain's `END_LVL`; harmless zero-padded tail rows.)*

**Combined takeaway:** SM-T810's `kernel_universal5433` matches **SM-N915's `asv-exynos5433.h` and `asv-exynos5433.c`** plus **N910H's `CONFIG_EXYNOS5433_ASV_NEON_WORKAROUND` in `asv-exynos5433_cal.c`**.

---

### R2.4 Precise Guard Design

#### R2.4.1 Fuse Words to Read (Read-Only, `CHIPID_ASV_TBL_BASE = 0x10004000`)

Read five 32-bit MMIO words via `devmem <addr> 32` (or `O_RDONLY` `/dev/mem` `mmap`). Never read chip-identifying `CHIPID` words at `0x10000000`.

| Name | Physical address | Bits | Mask / Shift | Field (`asv-exynos5433_cal.c`) | Reference chip value |
|---|---|---|---|---|---|
| `W_CFG` | `0x1000400C` | `[3:0]` | `w & 0xF` | `table_ver` (`:105`) | `8` (`0x8`) |
| `W_CFG` | `0x1000400C` | `[16]` | `(w >> 16) & 0x1` | `group_fused` (`:136`) | `1` |
| `W_CFG` | `0x1000400C` | `[26:24]` | `(w >> 24) & 0x7` | `dynimic_ema_egl1` (A57 EMA for `V > 900 mV`, `:133`) | `3` |
| `W_CFG` | `0x1000400C` | `[30:28]` | `(w >> 28) & 0x7` | `dynimic_ema_egl2` (A57 EMA for `V <= 900 mV`, `:134`) | `3` |
| `W_CPU` | `0x10004000` | `[3:0]` | `w & 0xF` | `egl_sg0` (A57 ≥ 1700 MHz, `:31,224`) *(unused ≤ 1500 MHz)* | `1` |
| `W_CPU` | `0x10004000` | `[7:4]` | `(w >> 4) & 0xF` | `egl_sg1` (A57 **1200–1500 MHz**, `:31,225`) | `1` |
| `W_CPU` | `0x10004000` | `[11:8]` | `(w >> 8) & 0xF` | `egl_sg2` (A57 **800–1100 MHz**, `:31,225`) | `1` |
| `W_CPU` | `0x10004000` | `[15:12]` | `(w >> 12) & 0xF` | `egl_lock` (`:31,258`) | `0` |
| `W_CPU` | `0x10004000` | `[19:16]` | `(w >> 16) & 0xF` | `kfc_sg0` (A53 **1200 MHz**, `:32,228`) | `1` |
| `W_CPU` | `0x10004000` | `[23:20]` | `(w >> 20) & 0xF` | `kfc_sg1` (A53 **800–1100 MHz**, `:32,229`) | `1` |
| `W_CPU` | `0x10004000` | `[27:24]` | `(w >> 24) & 0xF` | `kfc_sg2` (A53 **400–600 MHz**, `:32,229`) | `1` |
| `W_CPU` | `0x10004000` | `[31:28]` | `(w >> 28) & 0xF` | `kfc_lock` (`:32,258`) | `0` |
| `W_G3D` | `0x10004004` | `[3:0]` | `w & 0xF` | `g3d_sg0` (G3D **500–700 MHz**, `:33,232`) | `1` |
| `W_G3D` | `0x10004004` | `[7:4]` | `(w >> 4) & 0xF` | `g3d_sg1` (G3D **350–420 MHz**, `:33,233`) | `1` |
| `W_G3D` | `0x10004004` | `[11:8]` | `(w >> 8) & 0xF` | `g3d_sg2` (G3D **160–266 MHz**, `:33,233`) | `1` |
| `W_G3D` | `0x10004004` | `[15:12]` | `(w >> 12) & 0xF` | `g3d_lock` (`:33,258`) | `0` |
| `W_ABB` | `0x10004010` | `[20]` | `(w >> 20) & 0x1` | `is_fs_abb` (fused ABB override, `:112,448`) | `0` |
| `W_LIM` | `0x1000403C` | `[21]` | `(w >> 21) & 0x1` | `max_limit` (ATLAS max-freq limit, `:512`) | `0` |

*(MIF bits `0x10004004[31:16]` and INT/CAM word `0x10004008` are not needed for the guard because mainline never touches MIF/INT/CAM DVFS or ABB.)*

#### R2.4.2 Exact Condition for "The Reference Chip's Values Are Safe"

Checking every cell of `volt_table_{egl,kfc,g3d}_v0..v3` and `abb_table_{egl,kfc,g3d}_v0..v3` yields the exact **never-undervolt + matching ABB/EMA** predicate for running the reference board tables (`cpufreq.dtsi`, `gpu.dtsi`, `exynos5433-atlas-asv`, `t810-g3d-abb`) unchanged:

```text
All 5 words readable (and != 0xFFFFFFFF)
AND group_fused == 1                           (0x1000400C[16] == 1)
AND 6 <= table_ver <= 8                        (0x1000400C[3:0] in {6,7,8} -> v3; or strictly == 8)
AND ema1 == 3                                  (0x1000400C[26:24] == 3; optionally also ema2 [30:28] == 3)
AND is_fs_abb == 0                             (0x10004010[20] == 0 -> table ABB: EGL=8, KFC=bypass, G3D=8)
AND max_limit == 0                             (0x1000403C[21] == 0 -> not ATLAS freq-limited)
AND egl_lock == 0 AND kfc_lock == 0 AND g3d_lock == 0
AND egl_sg1 >= 1 AND egl_sg2 >= 1              (0x10004000[7:4] >= 1, [11:8] >= 1)
AND kfc_sg0 >= 1 AND kfc_sg1 >= 1 AND kfc_sg2 >= 1   (0x10004000[19:16], [23:20], [27:24] >= 1)
AND g3d_sg0 >= 1 AND g3d_sg1 >= 1 AND g3d_sg2 >= 1   (0x10004004[3:0], [7:4], [11:8] >= 1)
```

Why every single term is necessary and sufficient:
- **`group_fused == 1`:** Unfused chips fall back to `cal_get_ids_group()`, which can resolve to group `0` without populating `0x10004000`/`0x10004004`.
- **`6 <= table_ver <= 8` (`v3`):**
  - `ver 0..4` (`v0`/`v1`) use `ABB_BYPASS` on EGL and G3D (so `atlas-asv` and `t810-g3d-abb` writing `0x8` are wrong), have KFC `v1` +25 mV above `v3` at 400–900 MHz, have G3D `v0`/`v1` up to +112.5 mV above `v3`, and cap G3D at 550 MHz for `ver 0–1`.
  - `ver 5` (`v2`) has KFC +25 mV above `v3` at 400–900 MHz (undervolting G1 and G2).
  - `ver >= 9` is unmapped in Samsung CAL (`p_table == NULL`) and completely unknown.
  - *Conservative choice:* tightening `6 <= table_ver <= 8` to **`table_ver == 8`** avoids untested `ver 6–7` silicon in case `eagle.c` or `gpu_exynos5433.c` (absent from `reference/`) treats `6–7` differently from `8`.
- **Every active subgroup nibble `>= 1`:** On `v3`, `G0` is **12,500 µV above** `G1` at every board frequency (so `G0` would be undervolted on A57 800–1200 MHz, A53 400–1200 MHz, and G3D when cold). Conversely, for **all `G ∈ {1..15}`** (even accounting for KFC's `G10→G11` +12.5 mV step), `V_ref(G1) >= V_stock(v3, G)` at every board frequency on all three domains, and `v3` ABB (`0x8` / `BYPASS` / `0x8`) is identical for `G0–G15`.
  - *Overvolt / thermal note on `G >= 2`:* Accepting `G >= 1` never undervolts and stays well inside the hardware voltage ceiling (`<= 1.175 V` A57, `<= 1.1625 V` A53, `<= 1.175 V` G3D), so it is electrically safe; however, running a fast `G15` die at `G1` voltages overvolts it by up to `+175 mV` on A57 / `+150 mV` on A53 / `+137.5 mV` on G3D (higher power/heat), and `cpufreq.dtsi`'s `buck2_reg` `min = 987,500 µV` bumps `G8..G15`'s sboot 1.2 GHz rail up at probe. If the supervisor wants zero overvolting as well as zero undervolting until a full ASV driver exists, tighten `>= 1` to `== 1` (exact reference match).
- **`ema1 == 3`:** All board ATLAS OPPs are `>= 987,500 µV > 900,000 µV`, so `cal_set_ema()` selects `ema1` (`0x1000400C[26:24]`). Requiring `ema1 == 3` (and optionally `ema2 == 3`) ensures `exynos5433-atlas-asv`'s hardcoded `samsung,ema = <3>` matches stock.
- **`is_fs_abb == 0`:** A set bit 20 in `0x10004010` overrides `abb_table_*_v3` with fused 4-bit ABB values (and cannot even represent KFC's `ABB_BYPASS = 255`), invalidating hardcoded ABB `0x8` / bypass.
- **`max_limit == 0` and `*_lock == 0`:** Avoids frequency-capped silicon and avoids any voltage-lock floor (in case SM-T810's stock binary fixed `cal_get_lock_volt()`'s 10× typo).

#### R2.4.3 What a Non-Matching Chip Must Get (Piece by Piece)

When the guard condition fails (or any fuse word cannot be read), **no component may lower any rail below sboot's voltage or apply group-1 ABB/EMA**. Crucially, **three pieces act BEFORE userspace/initramfs can blacklist a module** — so a pure `modblacklist` guard is **not sufficient**; the non-matching chip needs either a **safe-mode DTB** selected/patched by the installer (plus an initramfs/kernel runtime re-check for image portability) or kernel-side fuse gating on the built-in drivers.

| Piece | Current behavior (`reference/project/`) | Hazard on a non-matching chip | Required change for a non-matching chip |
|---|---|---|---|
| **1. `cpufreq_dt` + CPU OPP tables** (`exynos5433-gts210wifi-cpufreq.dtsi:55-165`, module `cpufreq_dt`) | udev loads `cpufreq_dt`; scales A53 (400–1200 MHz) and A57 (800–1500 MHz) to `v3` G1 voltages. | Undervolts `v3` G0 (−12.5 mV), `v1`/`v2` A53 400–900 MHz (−25 mV), or unknown `ver >= 9`; could exceed `max_limit` cap. | **Off:** keep `cpufreq_dt` blacklisted (`t810.modblacklist=cpufreq_dt` in cmdline and/or `/etc/modprobe.d/`), **and** in the safe-mode DTB omit/delete `&cluster_a53_t810_opp_table` / `&cluster_a57_t810_opp_table` (and `operating-points-v2` on `cpu0..7`, so even manual `modprobe cpufreq_dt` cannot bind and scale clocks). Both clusters stay at sboot's 1.2 GHz clock and rail. |
| **2. `buck2_reg` / `buck3_reg` DT clamps** (`exynos5433-gts210wifi-cpufreq.dtsi:193-201`, **built-in PMIC probe**) | Sets `buck2_reg` `987500..1175000 µV` and `buck3_reg` `875000..1162500 µV`. | **Hidden boot-time undervolt even with `cpufreq_dt` off:** on a `v1`/`v2`/`v3` **Group-0** chip, sboot leaves `BUCK3` (A53 @ 1.2 GHz) at **`1,175,000 µV`**, which exceeds `regulator-max-microvolt = <1162500>`, causing the regulator core to clamp `BUCK3` **down by 12.5 mV at probe**. (And on `G8..G15`, `buck2_reg` `min = 987500` bumps sboot's 900–975 mV rail up at probe.) | **Must be widened:** remove those tight overrides in the safe-mode DTB (or unconditionally widen `buck2_reg` and `buck3_reg` in the shared DTB back to the base board window `600000..1500000 µV`, or at least `875000..1350000 µV`, which contains every `v0`–`v3` `G0–G15` 1.2 GHz voltage so regulator probe touches neither rail). |
| **3. Built-in `exynos5433-atlas-asv`** (`exynos5433-gts210wifi-cpufreq.dtsi:176-183`, `CPUFREQ.md` §9, **built-in `=y`**) | Probes at early boot and writes PMU `0x105C0780 = 0x80000088` (ABB `8`) and `0x11810330 = 0x00310310` (EMA `3`). | Runs before initramfs (cannot be blacklisted). Writes wrong ABB (`0x8` instead of `BYPASS`) on `ver 0..4` or `is_fs_abb == 1`, and writes wrong EMA (`3`) whenever `0x1000400C[26:24] != 3`. | **Off:** set `status = "disabled"` on `atlas-asv@11810000` in the safe-mode DTB **and/or** add a kernel cmdline gate (e.g. `t810.asv_safe=1`) or make `exynos5433-atlas-asv` itself read `0x1000400C` & `0x10004010` and bail out unless `6 <= ver <= 8 && is_fs_abb == 0 && ema1 == 3`. Leaves A57 ABB (`0x00000000`) and EMA (`0x00210210`) untouched as sboot left them. |
| **4. `panfrost` devfreq + GPU OPP table** (`exynos5433-gts210wifi-gpu.dtsi:81-127`, module `panfrost`) + **`t810-g3d-abb`** (`CPUFREQ.md:232,1100`) | `gpu.dtsi` runs `v3` G1 + 37.5 mV (912.5–1175 mV); `panfrost` probes at 160 MHz (`912.5 mV`) and scales up to 700 MHz; `t810-g3d-abb` writes G3D ABB `0x8` on `pd_g3d` power-on. | On a `v0` G0 chip (160 MHz stock = `1000 mV`) or `v3` G0 cold (`925 mV`), `panfrost` probing 160 MHz at `912.5 mV` immediately undervolts `BUCK6` below sboot's rail (`937.5`–`1025 mV`) and stock! And `t810-g3d-abb` writing `0x8` is wrong on `ver 0..4` (`ABB_BYPASS`) or `is_fs_abb == 1`. | **Two clean safe-mode options:**<br>• **Universal safe fallback (any chip, including `ver >= 9` or unreadable fuses):** Disable `t810-g3d-abb` and remove `operating-points-v2` from `&gpu` (or blacklist `panfrost` if `panfrost` cannot run without an OPP table; verify in kernel source) so `BUCK6` stays untouched at sboot's own 420 MHz ASV rail and G3D stays at ≤ 266 MHz.<br>• **Optional known-version (`0 <= ver <= 8`, `is_fs_abb == 0`, `g3d_lock == 0`) GPU scaling fallback:** Use `exynos5433-gts210wifi-gpufreq.dtsi`'s `gpu_opp_table_gts210` (verified exact `max(v0..v3, G0) + 37.5 mV`: 1037.5–1200 mV), delete `opp-600000000` and `opp-700000000` if `ver <= 1` (550 MHz cap), and keep `t810-g3d-abb` enabled only for `5 <= ver <= 8` (off / `ABB_BYPASS` for `ver <= 4`). |

**Enforcement architecture (defense in depth):**
1. **Installer (`installer-golden_asv.sh`):** Read all 5 words, evaluate the exact predicate above, log the decoded `(ver, fused, ema1/2, egl/kfc/g3d subgroups & locks, fs_abb, max_limit)` (never `0x10000000` CHIPID), and on mismatch install the **safe-mode boot configuration** (safe-mode DTB + `t810.modblacklist=cpufreq_dt`, plus warning on screen) instead of warning-and-proceeding with group-1 tables.
2. **Early-boot / kernel guard (protects swapped/cloned `boot.img`):** Make `exynos5433-atlas-asv` (and `t810-g3d-abb`) verify the fuses themselves before writing PMU/SYSREG, widen `buck2_reg`/`buck3_reg` bounds in the shared DTB so probe never clamps a G0 chip, and have initramfs re-run the same 5-word check before udev runs — adding `cpufreq_dt` (and `panfrost`, if the active DTB still has `gpu.dtsi`'s group-1 OPPs) to the runtime blacklist on mismatch.

#### R2.4.4 Is Staying at Sboot's Frequency and Voltage Safe, and What Does It Cost?

- **Electrically safe? Yes.** Sboot's `pmic_asv_init` decodes each chip's own fuses and sets that chip's own ASV voltage for A57 1.2 GHz (`BUCK2`), A53 1.2 GHz (`BUCK3`), G3D 266 MHz on its 420 MHz rail (`BUCK6`), MIF 825 MHz, and INT 400 MHz, with A57 ABB in bypass and EMA = 2 (`CPUFREQ.md:84-87,245-255,775-779`). The mainline kernel ran daily in this exact state prior to 2026-11-03. Provided `buck3_reg` does not clamp `1,175,000 µV` down to `1,162,500 µV` and neither `cpufreq_dt`, `atlas-asv`, nor group-1 `gpu.dtsi` runs, **no voltage below stock is ever applied**.
- **What it costs:**
  1. **No CPU passive thermal throttling below 115 °C (main operational caveat):** Without `cpufreq_dt`, the CPU cooling devices in `cpufreq.dtsi` do not exist. Under sustained 8-core load at fixed 1.2 GHz, `atlas1` hit 99 °C in 90 s (`CPUFREQ.md:978-985`), leaving only the 115 °C critical shutdown trip (tested and working in D4, `:1039-1043`, so silicon is protected, but sustained all-core load can trigger a power-off rather than smooth throttling).
  2. **No A57 burst above 1.2 GHz (loss of 1.3–1.5 GHz):** 20% lower peak single-thread clock (1.2 vs. 1.5 GHz; estimated 14–22% slower CPU-bound rendering/JS, though Chromium GPU-renders web pages so browsing remains usable when GPU works, `CPUFREQ.md:10-18`).
  3. **Higher idle/light-load CPU power and die temperature:** Both clusters stay at their 1.2 GHz voltages instead of scaling down to 400 MHz (A53) / 800 MHz (A57). Screen-off A53-only idle penalty is modest (~60–90 mW, 4–6% of 1.48 W idle draw, `CPUFREQ.md:26,926-931`), with ~1 W higher draw under light/steady A53 load (`:886-887`) and ~6–7 °C warmer idle die (`:922-924`).
  4. **GPU performance vs. power trade-off:** Keeping G3D fixed on sboot's rail (≤ 266 MHz, or `panfrost` off) loses GPU scaling (2.6–4.4× peak clock vs. 700 MHz, hurting Chromium/compositing); using `gpufreq.dtsi`'s G0 envelope on `ver 0..8` keeps full GPU scaling at the cost of overvolting fast GPUs (up to +137.5 mV on `v3` G15) and higher GPU heat.
  5. **No cold-temperature (+37.5 mV) boost below 19 °C (`TMU_COLD`):** Sboot's static 1.2 GHz rails are room-temperature stock voltages without stock's ≤ 19 °C cold offset (same caveat as the reference tablet's daily kernel at ≤ 1.2 GHz, `CPUFREQ.md:309,313-315`).

---

### R2.5 What Is Still Uncertain

1. **No SM-T810 (`gts210wifi`) stock GPL source in `reference/`:** Samsung's Note 4 (`SpaceLemon-N910H-Kernel`) and Note Edge (`SM-N915`) files match the reference SM-T810's v8 G1 logs 35/35, and their line numbers match `kernel_universal5433` citations in `CPUFREQ.md` and `gpufreq.dtsi`, but we still cannot directly verify whether SM-T810's stock binary diverges for any other group (`0, 2–15`) or table version (`0–7`, `9+`).
2. **Table versions `9..15`:** Completely unmapped in Samsung's `asv-exynos5433_cal.c` (`ver <= 8` is the highest branch). Unknown whether later SM-T810 production lots ever fused `ver >= 9` with a `v4+` table in a newer Samsung kernel drop.
3. **Table versions `6` and `7` outside CAL:** In `asv-exynos5433_cal.c`, `ver 6, 7, 8` all use `v3` voltages and ABB identically, but `exynos5433-eagle-cpufreq.c` and `gpu_exynos5433.c` are not in `reference/`, so any version-specific frequency cap or workaround between `ver 6–7` and `ver 8` is unverified (`CPUFREQ.md:328` only confirms `ver 8` takes `eagle.c`'s default branch).
4. **Exact ATLAS cap for `is_max_limit_sample()` (`0x1000403C` bit 21):** CAL only exports the boolean; the capped frequency lives in `eagle.c` (absent from `reference/`).
5. **Real-world SM-T810 fuse distribution:** Only one physical unit has been read (`0x33010008`, all G1, locks 0, `is_fs_abb = 0`, `max_limit = 0`). Unknown whether non-zero `lockvalue` nibbles (and whether SM-T810's stock binary fixed `cal_get_lock_volt()`'s 10× typo), `is_fs_abb == 1`, `ema1 != 3`, or unfused IDS dies exist on other SM-T810 units.
6. **Non-monotonic `G10 → G11` (+12.5 mV) step in `volt_table_kfc_v3` (and `G11 → G12` in `volt_table_mif_v3`):** Present verbatim in both N915 and N910H; unclear if intentional or a Samsung table typo, though copying `v3` verbatim matches stock.
7. **`panfrost` behavior without `operating-points-v2` in this kernel tree:** Not verified from source in `reference/` whether mainline `panfrost` degrades cleanly to fixed clock/sboot rail when `operating-points-v2` is removed from `&gpu`, or whether it requires a single-OPP table / `gpu_opp_table_gts210` envelope or module blacklisting.
8. **Cold-start behavior at ≤ 19 °C (`TMU_COLD`)** on sboot's static 1.2 GHz rails (which carry no +37.5 mV cold margin).
