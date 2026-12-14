"""Reproduce the numbers in the Collatz note (docs/paper/collatz-note) from this checkout.

    python scripts/reproduce_collatz_note.py [--keep DIR] [--corrupt]

Needs Python 3.13 and NumPy only (the study was run with Python 3.13.13 and
NumPy 2.4.6). Takes about three minutes. Nothing in the repository is written.

Part 1, PX-COL-004 (the prospective study, note Section 5):
  * runs the seven semantic tests;
  * reruns the frozen test phase from scratch into a new directory;
  * checks that the regenerated selections, reference table, run records and
    summary equal the committed ones, and that the selection hash equals the
    hash in the results (study.py writes it before computing any stopping
    time; it was first committed together with the results);
  * runs the verifier (a separate implementation) on the regenerated output;
  * prints the headline and secondary numbers the note quotes.
  With --corrupt it also checks that the verifier rejects a perturbed stopping
  time (adds about ten minutes).

Part 2, PX-COL-002 (note Sections 3 and 4): checks the bundle hash, extracts
it to a new directory and runs the reanalysis scripts that give the drift
slopes, R^2 values, tie counts, tie-fair yields and the exploratory policy
scan, and counts the inputs with 2^m < 5n after a 32-step prefix.

Part 3: the tie fraction in the PX-COL-001 domain (binary-length strata of
2..10^6, the six anchors excluded, top ceil(M/20) per stratum).

Exit status is non-zero if any check fails.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COL004 = ROOT / "src" / "experiments" / "px-col-004"
COL002 = ROOT / "src" / "experiments" / "px-col-002"
REANALYSIS = ROOT / "scripts" / "research" / "col002_reanalysis"
FREEZE_COMMIT = "13716c5d099bb291a6959a67986ed2eaa1d62585"
# Recorded in docs/experiments/px-col-004-results.md and test/selections.sha256 (commit 6310538).
FROZEN_SELECTIONS_SHA256 = "f05e206bd34fb938a35e16b5c7794e9a99cc30441bb26bb42a8c175bd44d4162"

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("  ok    " if ok else "  FAIL  ") + what)
    if not ok:
        failures.append(what)


def run(args: list[str], cwd: Path, expect_ok: bool = True) -> subprocess.CompletedProcess[str]:
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if expect_ok and p.returncode != 0:
        print(p.stdout[-2000:], p.stderr[-2000:], sep="\n")
    return p


def gz_sha256(path: Path) -> str:
    with gzip.open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def gz_lines(path: Path) -> list[bytes]:
    """Decompressed lines with line endings removed.

    The frozen study.py writes runs.jsonl.gz in gzip text mode without newline="",
    so the committed file (written on Windows) ends lines with CRLF and a Linux
    rerun with LF. Comparing lines makes the check about content, not platform.
    """
    with gzip.open(path, "rb") as f:
        return f.read().splitlines()


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def part1(work: Path, corrupt: bool) -> None:
    print("\n== Part 1: PX-COL-004")
    py = sys.executable
    p = run([py, "-m", "unittest", "test_study"], COL004)
    check(p.returncode == 0, "seven semantic tests pass")

    out = work / "px-col-004-test"
    print("  rerunning the frozen test phase (about 80 s) ...")
    p = run(
        [py, "study.py", "test", "--output", str(out), "--freeze-commit", FREEZE_COMMIT], COL004
    )
    check(p.returncode == 0, "study.py test completed")
    if p.returncode != 0:
        return

    committed = COL004 / "test"
    for name in ("selections.jsonl.gz", "reference.csv.gz", "runs.jsonl.gz"):
        check(
            gz_lines(out / name) == gz_lines(committed / name),
            f"regenerated {name} equals committed",
        )
    check(
        gz_sha256(out / "selections.jsonl.gz") == FROZEN_SELECTIONS_SHA256,
        "selection hash equals the recorded hash",
    )
    check(
        (committed / "selections.sha256").read_text().strip() == FROZEN_SELECTIONS_SHA256,
        "committed selections.sha256 equals the recorded hash",
    )
    check(
        load_json(out / "summary.json") == load_json(committed / "summary.json"),
        "regenerated summary equals committed",
    )
    check(
        load_json(out / "windows.json") == load_json(committed / "windows.json"),
        "regenerated windows equal committed",
    )

    print("  running the independent verifier (about 90 s) ...")
    p = run([py, "verify.py", str(out)], COL004)
    check(
        p.returncode == 0 and "ALL CHECKS PASSED" in p.stdout,
        "verify.py accepts the regenerated output",
    )
    if corrupt:
        print("  running the verifier with --corrupt (slow) ...")
        p = run([py, "verify.py", str(out), "--corrupt"], COL004, expect_ok=False)
        check(p.returncode != 0, "verify.py --corrupt rejects a perturbed stopping time")

    s = load_json(out / "summary.json")
    assert isinstance(s, dict)
    wins = s["windows"]
    lowers = sorted(wins, key=int)

    def col(budget: str, f) -> list[float]:
        return [f(wins[w][budget]) for w in lowers]

    r1024 = col("1024", lambda r: r["halving_over_odd32"])
    r256 = col("256", lambda r: r["halving_over_odd32"])
    work_ratio = col("1024", lambda r: r["halving"]["mean_charged"] / r["odd32"]["mean_charged"])
    hits = col("1024", lambda r: r["halving"]["mean_fair_hits"] / r["odd32"]["mean_fair_hits"])
    odd64 = col("1024", lambda r: r["odd64"]["fair_yield_ratio"] > r["odd32"]["fair_yield_ratio"])
    print("\n  Numbers quoted in the note (B = 1,024 unless stated, tie-fair credit):")
    print(f"    windows where halving beats odd32: {sum(x > 1 for x in r1024)} of {len(r1024)}")
    print(
        f"    halving/odd32 yield ratio: median {statistics.median(r1024):.3f}, range {min(r1024):.3f} to {max(r1024):.3f}"
    )
    for e in (25, 29, 33, 37):
        part = [r for w, r in zip(lowers, r1024, strict=True) if 2**e <= int(w) < 2 ** (e + 1)]
        print(f"      octave 2^{e}: median {statistics.median(part):.3f} over {len(part)} windows")
    print(
        f"    B = 256: halving wins {sum(x > 1 for x in r256)} of {len(r256)}, median {statistics.median(r256):.3f}, range {min(r256):.3f} to {max(r256):.3f}"
    )
    print(f"    median charged work, halving/odd32: {statistics.median(work_ratio):.3f}")
    print(f"    median mean tie-fair hits, halving/odd32: {statistics.median(hits):.3f}")
    print(f"    windows where odd64 beats odd32: {sum(odd64)} of {len(odd64)}")
    # Post hoc, descriptive: odd64 is a prespecified secondary policy, but this ratio
    # was not a prespecified endpoint. odd64 pays about the same charged work.
    vs64 = col("1024", lambda r: r["halving"]["fair_yield_ratio"] / r["odd64"]["fair_yield_ratio"])
    work64 = col("1024", lambda r: r["halving"]["mean_charged"] / r["odd64"]["mean_charged"])
    print(
        f"    post hoc: halving beats odd64 in {sum(x > 1 for x in vs64)} of {len(vs64)}, median ratio "
        f"{statistics.median(vs64):.3f} (range {min(vs64):.3f} to {max(vs64):.3f}); median work halving/odd64 {statistics.median(work64):.3f}"
    )
    for pol in ("uniform", "odd32", "odd64", "halving"):
        y = col("1024", lambda r, p=pol: r[p]["fair_yield_ratio"])
        h = col("1024", lambda r, p=pol: r[p]["mean_fair_hits"])
        print(
            f"    {pol:8s} yield/uniform expectation: median {statistics.median(y):.3f}, range {min(y):.3f} to {max(y):.3f}; median mean hits {statistics.median(h):.2f}"
        )
    lab = {
        p: statistics.median(col("1024", lambda r, p=p: r[p]["label_yield_ratio"]))
        for p in ("uniform", "odd32", "halving")
    }
    print("    label credit medians: " + ", ".join(f"{k} {v:.3f}" for k, v in lab.items()))


def part2(work: Path) -> None:
    print("\n== Part 2: PX-COL-002 reanalysis")
    expected = (COL002 / "bundle.sha256").read_text().split()[0]
    digest = hashlib.sha256((COL002 / "bundle.zip").read_bytes()).hexdigest()
    check(digest == expected, "bundle.zip matches bundle.sha256")
    bundle = work / "px-col-002-bundle"
    bundle.mkdir()
    with zipfile.ZipFile(COL002 / "bundle.zip") as z:
        z.extractall(bundle)
    py = sys.executable
    jobs: tuple[tuple[str, list[str], str], ...] = (
        ("model.py", [], "drift slopes and R^2, note Table 1"),
        ("ties.py", [], "targets decided by the tie rule, note Section 4"),
        ("paired.py", ["test"], "label vs tie-fair yields and paired margins, note Table 2"),
        ("policies.py", ["test"], "exploratory post hoc policy scan, note Section 5"),
    )
    for script, args, what in jobs:
        print(f"\n  -- {script} ({what})")
        p = run([py, "-I", str(REANALYSIS / script), str(bundle), *args], work)
        check(p.returncode == 0, f"{script} ran")
        print("\n".join("    " + line for line in p.stdout.strip().splitlines()))
    print("\n  -- prefix condition 2^m < 5n at h = 32 (note Section 3)")
    prefix_condition()


def prefix_condition() -> None:
    """Share of inputs with 2^m < 5n after a 32-step prefix (note Section 3)."""
    for lo in (2_097_152, 33_554_432, 536_870_912):
        ok = 0
        for n in range(lo, lo + 100_000):
            x, m = n, 0
            for _ in range(32):
                if x == 1:
                    break
                if x % 2:
                    x = 3 * x + 1
                else:
                    x //= 2
                    m += 1
            ok += 2**m < 5 * n
        print(f"    window {lo}: 2^m < 5n for {ok / 100_000:.1%} of inputs")


def part3() -> None:
    """Tie rule in the PX-COL-001 domain (note Section 4): binary-length strata of 2..10^6."""
    print("\n== Part 3: tie rule in the PX-COL-001 domain")
    import math

    import numpy as np

    top = 10**6
    tau = np.zeros(top + 1, dtype=np.int64)
    for n in range(2, top + 1):
        x, s = n, 0
        while x >= n:
            x = x // 2 if x % 2 == 0 else 3 * x + 1
            s += 1
        tau[n] = s + tau[x]
    anchors = {27, 703, 871, 6171, 77031, 837799}
    total_k = tie_assigned = 0
    for b in range(2, 21):
        ns = np.array(
            [n for n in range(2 ** (b - 1), min(top, 2**b - 1) + 1) if n >= 2 and n not in anchors]
        )
        t = tau[ns]
        k = math.ceil(len(ns) / 20)
        order = np.lexsort((ns, -t))  # largest tau first, smaller input first on ties
        threshold = t[order[k - 1]]
        tie_assigned += int(np.sum(t[order[:k]] == threshold))
        total_k += k
    print(
        f"    targets {total_k}, of which decided by the smaller-input tie rule: {tie_assigned} ({tie_assigned / total_k:.1%})"
    )
    check(total_k == 50_010, "PX-COL-001 target count is 50,010")


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--keep",
        type=Path,
        help="write outputs here (must not exist) instead of a temporary directory",
    )
    ap.add_argument(
        "--corrupt",
        action="store_true",
        help="also check that the verifier rejects corrupted input",
    )
    a = ap.parse_args()
    import numpy

    print(
        f"Python {platform.python_version()}, NumPy {numpy.__version__} (study ran on 3.13.13 / 2.4.6)"
    )
    if a.keep:
        a.keep.mkdir(parents=True, exist_ok=False)
        work = a.keep.resolve()
    else:
        work = Path(tempfile.mkdtemp(prefix="collatz-note-"))
    try:
        part1(work, a.corrupt)
        part2(work)
        part3()
    finally:
        if not a.keep:
            shutil.rmtree(work, ignore_errors=True)
    print()
    if failures:
        print(f"FAILED: {len(failures)} check(s): " + "; ".join(failures))
        sys.exit(1)
    print("ALL REPRODUCTION CHECKS PASSED")


if __name__ == "__main__":
    main()
