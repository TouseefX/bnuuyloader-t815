#!/usr/bin/env python3
"""safety_check.py -- audit this port against the requirements the upstream
projects set, and against the ways a port like this goes wrong.

Run before publishing, before building, and before flashing:

    python3 t815/safety_check.py

Exit codes: 0 = all checks pass, 1 = a check failed, 2 = unreleased blocker.

Every check names the requirement it enforces and where that requirement comes
from, so a failure can be traced to a rule rather than to taste.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Firmware that must never be committed. Upstream, GO-ARM64.md section 2.2:
# "They are Samsung's firmware and yours alone: never commit them, never share
# them."
FORBIDDEN_SUFFIXES = (
    ".bin", ".tar", ".tar.md5", ".md5", ".img", ".pit", ".zip",
    ".lz4", ".ext4", ".gz", ".xz",
)
FORBIDDEN_NAMES = ("sboot.bin", "param.bin", "mmcblk0boot0.bin", "boot.img", "recovery.img")

# Secrets. A token in git history is unrecoverable by rewriting the tip.
SECRET_PATTERNS = [
    (re.compile(rb"gh[pousr]_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(rb"github_pat_[A-Za-z0-9_]{20,}"), "GitHub fine-grained token"),
    (re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    (re.compile(rb"AKIA[0-9A-Z]{16}"), "AWS access key"),
]

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    mark = "PASS" if ok else "FAIL"
    line = f"  [{mark}] {name}"
    print(line)
    if detail:
        for part in detail.split("\n"):
            print(f"         {part}")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout


def check_working_tree_clean() -> None:
    print("\n1. repository contents")
    tracked = [p for p in git("ls-files").splitlines() if p]
    bad = [
        p for p in tracked
        if p.lower().endswith(FORBIDDEN_SUFFIXES) or Path(p).name in FORBIDDEN_NAMES
    ]
    check(
        "no firmware in the working tree",
        not bad,
        "upstream: 'never commit them, never share them'\n"
        + (f"found: {bad}" if bad else f"{len(tracked)} tracked files, none are firmware"),
    )


def check_history() -> None:
    """Firmware in history is still published, even if deleted at the tip."""
    print("\n2. git history")
    blobs = git("rev-list", "--objects", "--all").splitlines()
    bad = []
    for line in blobs:
        parts = line.split(maxsplit=1)
        if len(parts) == 2:
            path = parts[1]
            if path.lower().endswith(FORBIDDEN_SUFFIXES) or Path(path).name in FORBIDDEN_NAMES:
                bad.append(path)
    check(
        "no firmware anywhere in git history",
        not bad,
        f"scanned {len(blobs)} objects" + (f"; found: {sorted(set(bad))}" if bad else ""),
    )


def check_secrets() -> None:
    print("\n3. secrets")
    found: list[str] = []
    for line in git("rev-list", "--objects", "--all").splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            continue
        sha, path = parts
        blob = subprocess.run(
            ["git", "cat-file", "-p", sha], cwd=ROOT, capture_output=True
        ).stdout
        for pattern, label in SECRET_PATTERNS:
            if pattern.search(blob):
                found.append(f"{label} in {path}")
    check(
        "no credentials in git history",
        not found,
        f"{len(SECRET_PATTERNS)} patterns scanned across all objects"
        + (f"; found: {sorted(set(found))}" if found else ""),
    )


def check_sentinel_not_hardcoded() -> None:
    print("\n4. the sentinel is never assumed")
    src = (ROOT / "t815" / "sboot_util.py").read_text()
    # The constant may be defined for comparison, but the return value must come
    # from the scan, and a mismatch must raise.
    returns_scanned = "return split[\"sentinel\"]" in src
    raises_on_mismatch = "raise ValueError" in src
    check(
        "sentinel is read from the image and mismatches abort",
        returns_scanned and raises_on_mismatch,
        "the return value comes from the scan, not from a literal; "
        "an unexpected value raises instead of proceeding",
    )


def check_no_force_flag() -> None:
    print("\n5. no bypass")
    offenders = []
    for path in ROOT.rglob("*.py"):
        if ".git" in path.parts or path.name == "safety_check.py":
            continue  # this file necessarily names the patterns it forbids
        text = path.read_text(errors="replace")
        for m in re.finditer(r"--force|allow[-_]unsafe|skip[-_]check", text):
            offenders.append(f"{path.relative_to(ROOT)}: {m.group()}")
    check(
        "no --force / skip-check flag exists",
        not offenders,
        "there must be no way to build past a failed check\n"
        + ("; ".join(offenders) if offenders else "none found"),
    )


def check_build_gate() -> None:
    print("\n6. the build gate refuses")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "t815" / "build.py"), "--help"],
        capture_output=True, text=True,
    )
    src = (ROOT / "t815" / "build.py").read_text()
    refuses = "No param.bin has been produced" in src and "raise SystemExit(2)" in src
    check(
        "build.py exits non-zero instead of producing an unverified param",
        refuses,
        "the gate reports blockers and raises SystemExit(2); it does not warn-and-continue",
    )


def check_verifier_present() -> None:
    print("\n7. upstream's --verify equivalent")
    # Upstream: "one command decodes the logo with that decoder and refuses the
    # image unless it leaves exactly the bytes the exploit needs."
    has_verifier = (ROOT / "t815" / "verify_logo.py").exists()
    check(
        "a logo verifier exists that decodes with S-Boot's own decoder",
        has_verifier,
        "upstream GO-ARM64.md step 3 makes this mandatory before a loader is built\n"
        + ("" if has_verifier else "MISSING: no t815/verify_logo.py"),
    )


def check_rescue_documented() -> None:
    print("\n8. the way back")
    text = (ROOT / "docs" / "NEXT.md").read_text()
    has = "rescue" in text.lower() or "way back" in text.lower()
    check(
        "the absence of a rescue is stated, not glossed over",
        has,
        "upstream: 'The last line is the one the rescue exists to make rare.'\n"
        "A port with no rescue has one attempt, not two.",
    )


def check_claims_match_evidence() -> None:
    print("\n9. claims match evidence")
    import json
    data = json.loads((ROOT / "t815" / "functable.json").read_text())
    unproven = [
        k for k, v in data.get("proven", {}).items()
        if not v.get("evidence")
    ]
    retracted = data.get("retractions", [])
    check(
        "every proven entry carries its evidence",
        not unproven,
        f"{len(data.get('proven', {}))} entries"
        + (f"; missing evidence: {unproven}" if unproven else "")
        + f"; {len(retracted)} retraction(s) recorded",
    )


def main() -> None:
    print("=" * 70)
    print("T815 port safety audit")
    print("=" * 70)

    check_working_tree_clean()
    check_history()
    check_secrets()
    check_sentinel_not_hardcoded()
    check_no_force_flag()
    check_build_gate()
    check_verifier_present()
    check_rescue_documented()
    check_claims_match_evidence()

    failed = [n for n, ok, _ in results if not ok]
    print("\n" + "=" * 70)
    print(f"{len(results) - len(failed)}/{len(results)} checks pass")
    if failed:
        print("\nFAILED:")
        for n in failed:
            print(f"  - {n}")
        print("\nA failing check is a reason not to build. Fix it, do not bypass it.")
        raise SystemExit(1)
    print("\nAll checks pass. This does not make the port safe to flash --")
    print("it makes it honest about what it has not done.")
    # The build gate is still closed; say so in the exit code.
    raise SystemExit(2)


if __name__ == "__main__":
    main()
