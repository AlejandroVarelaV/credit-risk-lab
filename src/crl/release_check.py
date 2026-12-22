"""Release check: what is tracked, with flags, and what the whole history ever held. Read-only on git; it prints counts and paths, never file content.

Flags on the tracked files: data-like extensions, files over 1 MB, anything under data/, and the pattern of a Freddie Mac loan sequence number
(F, two digits, Q, a digit, six or more digits) in text files. The history is searched for the same extensions and paths in any commit, and
for the identifier pattern in any added line of any commit. A made-up identifier in a test (documented there) is reported as such, not hidden.
Gitleaks over the history is a separate step (`make release-check` runs it).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_SUFFIX = {".parquet", ".duckdb", ".zip", ".csv", ".txt", ".db", ".feather", ".arrow", ".pkl", ".joblib", ".npy", ".npz"}
ALLOWED_TXT = {"requirements.in", "requirements.lock"}
LOAN_ID = re.compile(rb"F\d{2}Q\d\d{6,}")
MADE_UP = {"tests/test_zero_balance_guard.py"}  # the made-up identifier GHOST in that test, see the comment there
# One earlier commit quoted that same made-up identifier in a comment of this file. History is not rewritten, so the pair is listed.
# Checked against the raw origination files: 0 matches (aggregate count, 2026-12-22).
MADE_UP_HISTORY = {("73990be6", "src/crl/release_check.py")}
TEXT = {".py", ".md", ".json", ".sql", ".yml", ".yaml", ".ts", ".tsx", ".mjs", ".css", ".html", ".svg", ".txt", ".toml", ".lock", ".in"}
HISTORY_DATA = {".parquet", ".duckdb", ".zip", ".csv", ".db"}
BIG = 1_000_000
ALLOWED = {  # tracked on purpose: not loan-level data
    "config/scenarios/fed_2019.csv": "the Federal Reserve's published 2019 scenario paths (macro series)",
    "src/crl/viz/fonts/OFL-InterTight.txt": "font licence text",
    "src/crl/viz/fonts/OFL-SourceSans3.txt": "font licence text",
}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def main() -> int:
    files = git("ls-files", "-z").decode().split("\0")[:-1]
    print(f"tracked files: {len(files)}   commits (all refs): {len(git('rev-list', '--all').split())}")
    flags: dict[str, list[str]] = {}
    for f in files:
        p = ROOT / f
        size = p.stat().st_size if p.exists() else 0
        why = []
        if f in ALLOWED:
            why.append(f"allowed: {ALLOWED[f]}")
        elif Path(f).suffix.lower() in DATA_SUFFIX and Path(f).name not in ALLOWED_TXT and not f.endswith("robots.txt"):
            why.append("data-like extension")
        if f.startswith("data/") and not f.startswith("data/ecl/baseline_hashes"):
            why.append("under data/")
        if size > BIG:
            why.append(f"{size / 1e6:.2f} MB")
        if p.exists() and Path(f).suffix.lower() in TEXT:
            n = len(LOAN_ID.findall(p.read_bytes()))
            if n:
                why.append(f"{n} match(es) of the loan sequence pattern" + (" (made-up identifier, documented)" if f in MADE_UP else ""))
        if why:
            flags[f] = why
    print("\nflagged tracked files:")
    for f, why in sorted(flags.items()):
        print(f"  {f}: {'; '.join(why)}")
    if not flags:
        print("  none")

    paths = {p for p in git("log", "--all", "--name-only", "--pretty=format:", "-z").decode().split("\0") if p.strip()}
    in_data = lambda p: p.startswith("data/") and not p.startswith("data/ecl/baseline_hashes")  # noqa: E731
    bad_paths = sorted(p for p in paths if p not in ALLOWED and (in_data(p) or Path(p).suffix.lower() in HISTORY_DATA))
    print(f"\nhistory: {len(paths)} distinct paths ever committed; data-like or under data/: {len(bad_paths)}")
    for p in bad_paths:
        print(f"  {p}")

    hits: dict[tuple[str, str], int] = {}
    for rev in git("rev-list", "--all").decode().split():
        path = ""
        for line in git("show", "--no-color", "--pretty=format:", "--unified=0", rev).split(b"\n"):
            if line.startswith(b"+++ b/"):
                path = line[6:].decode()
            elif line.startswith(b"+") and not line.startswith(b"+++") and LOAN_ID.search(line):
                hits[(rev[:8], path)] = hits.get((rev[:8], path), 0) + 1
    print("\nhistory: added lines matching the loan sequence pattern, by commit and file:", {f"{r} {p}": n for (r, p), n in hits.items()} or "none")
    stray = {k: n for k, n in hits.items() if k[1] not in MADE_UP and k not in MADE_UP_HISTORY}
    blocking = {f: w for f, w in flags.items() if any(x.startswith(("data-like", "under data/")) or ("loan sequence" in x and f not in MADE_UP) for x in w)}
    print(f"\nblocking (data-like, under data/, unexplained identifier): {len(blocking)} tracked, "
          f"{len(bad_paths)} in history, {len(stray)} identifier hits in history")
    print("size flags are informational")
    return 1 if (blocking or bad_paths or stray) else 0


if __name__ == "__main__":
    sys.exit(main())
