#!/bin/sh
# pc_preflight.sh -- run this on the PC before writing anything to the tablet.
#
# It checks the things that, if wrong, turn a failed attempt into a lost tablet:
# the image hashes, the stock PARAM backup, the presence of a flash tool, and
# whether download mode is reachable.
#
# Usage:  sh tools/pc_preflight.sh dist/param.bin PARAM-stock.bin
#
# Exit 0 = safe to proceed. Anything else = do not write.

set -u

PARAM="${1:-}"
STOCK="${2:-}"
fail=0

say()  { printf '  %s\n' "$*"; }
ok()   { printf '  [ok]   %s\n' "$*"; }
bad()  { printf '  [FAIL] %s\n' "$*"; fail=1; }
warn() { printf '  [warn] %s\n' "$*"; }

printf '=== T815 preflight ===\n\n'

# ---- 1. the image we intend to write -------------------------------------
printf '1. the loader image\n'
if [ -z "$PARAM" ] || [ ! -f "$PARAM" ]; then
  bad "no image given (usage: $0 dist/param.bin PARAM-stock.bin)"
else
  size=$(wc -c < "$PARAM")
  say "size   $size bytes"
  if [ "$size" -ge 8388608 ]; then
    bad "larger than the 8 MiB PARAM partition"
  else
    ok "fits the PARAM partition"
  fi
  if command -v sha256sum >/dev/null 2>&1; then
    sum=$(sha256sum "$PARAM" | cut -d' ' -f1)
    say "sha256 $sum"
    if [ -f dist/manifest.json ]; then
      want=$(sed -n 's/.*"param_sha256": *"\([0-9a-f]*\)".*/\1/p' dist/manifest.json)
      if [ -n "$want" ] && [ "$sum" = "$want" ]; then
        ok "matches manifest.json"
      else
        bad "does NOT match manifest.json ($want)"
      fi
    else
      warn "no dist/manifest.json to compare against"
    fi
  else
    warn "no sha256sum; skipping hash check"
  fi
  # the forged tail must be present and well formed
  if command -v python3 >/dev/null 2>&1; then
    if python3 t815/verify_logo.py --param "$PARAM" --sboot sboot.bin >/tmp/verify.log 2>&1; then
      ok "verify_logo.py: ACCEPTED"
    else
      rc=$?
      if [ "$rc" -eq 2 ]; then
        warn "verify_logo.py accepted it, but calibration is unproven"
      else
        bad "verify_logo.py REFUSED it -- see /tmp/verify.log"
      fi
    fi
  else
    warn "no python3; cannot run verify_logo.py"
  fi
fi

# ---- 2. the way back -----------------------------------------------------
printf '\n2. the way back\n'
if [ -z "$STOCK" ] || [ ! -f "$STOCK" ]; then
  bad "no stock PARAM backup given. Without it there is no recovery."
else
  size=$(wc -c < "$STOCK")
  if [ "$size" -eq 8388608 ] || [ "$size" -eq 1157120 ] || [ "$size" -gt 1000000 ]; then
    ok "stock PARAM present ($size bytes)"
  else
    bad "stock PARAM looks wrong ($size bytes)"
  fi
  if command -v tar >/dev/null 2>&1; then
    if tar -tf "$STOCK" 2>/dev/null | grep -q 'logo.jpg'; then
      ok "it is a PARAM tar containing logo.jpg"
    else
      bad "it does not look like a PARAM image"
    fi
  fi
fi

# ---- 3. tools ------------------------------------------------------------
printf '\n3. a flash tool\n'
found=""
for t in heimdall odin Odin3; do
  command -v "$t" >/dev/null 2>&1 && found="$found $t"
done
if [ -n "$found" ]; then
  ok "found:$found"
else
  bad "neither heimdall nor Odin on PATH"
fi

# ---- 4. download mode ----------------------------------------------------
printf '\n4. is the tablet reachable in download mode?\n'
if command -v heimdall >/dev/null 2>&1; then
  out=$(heimdall detect 2>&1 || true)
  case "$out" in
    *Detected*) ok "heimdall sees a device" ;;
    *) warn "heimdall does not see a device. Put the tablet in download mode"
       warn "and re-run. Test this BEFORE you need it." ;;
  esac
else
  warn "cannot test download mode without heimdall"
fi

# ---- verdict -------------------------------------------------------------
printf '\n=== '
if [ "$fail" -eq 0 ]; then
  printf 'safe to proceed ===\n'
  printf '\nReminder: if the first boot shows no change on screen, the loader\n'
  printf 'hung before handing back. Recovery is the stock PARAM, nothing else.\n'
  exit 0
else
  printf 'DO NOT WRITE ===\n'
  printf '\nFix the failures above. A wrong image here is not a brick until it\n'
  printf 'is written; after that it is.\n'
  exit 1
fi
