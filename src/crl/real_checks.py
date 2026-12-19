"""Leakage and reference checks on a real vintage. Prints counts only, never a loan-level row.

  python -m crl.real_checks truncation 2006 2008-12     features identical for observations <= T after deleting perf rows > T
  python -m crl.real_checks label 2006                  mart_pd_panel identical after deleting perf rows after Dec 2019
  python -m crl.real_checks reference 2006              plain-Python episode reference vs int_default_episodes, streaming
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

from crl import config, dbt_run, leakcheck
from crl.reference import ref_episodes

BASE = config.paths("real")["base"]


def truncated_copy(vintage: int, last_period: str, name: str) -> Path:
    """Copy one vintage's Parquet (+macro) under data/tmp, keeping only perf rows with period <= last_period (YYYYMM)."""
    dst = BASE / "tmp" / name
    shutil.rmtree(dst, ignore_errors=True)
    for kind in ("orig", "perf"):
        (dst / "parquet" / kind / f"vintage={vintage}").mkdir(parents=True)
    shutil.copytree(BASE / "macro", dst / "macro")
    shutil.copy(BASE / "parquet" / "orig" / f"vintage={vintage}" / "data.parquet", dst / "parquet" / "orig" / f"vintage={vintage}" / "data.parquet")
    con = config.connect(":memory:", BASE / "tmp" / "duck")
    src = BASE / "parquet" / "perf" / f"vintage={vintage}" / "data.parquet"
    out = dst / "parquet" / "perf" / f"vintage={vintage}" / "data.parquet"
    con.execute(f"COPY (SELECT * FROM read_parquet('{src}') WHERE period <= '{last_period}') TO '{out}' (FORMAT parquet, COMPRESSION zstd)")
    n = con.execute(f"SELECT count(*) FROM read_parquet('{out}')").fetchone()[0]
    con.close()
    print(f"  truncated copy: perf rows kept (period <= {last_period}) = {n}")
    return dst


def build(dst: Path, vintage: int, select: str) -> None:
    dbt_run.run_dbt(["run", "--select", select], "real", vintage=vintage, data_dir=dst, db=dst / "crl.duckdb")


def verdict(res: dict, dst: Path) -> bool:
    ok = res["identical"] and res["rows_full"] > 0  # an empty comparison is not a pass
    print("  " + ("PASS" if ok else "FAIL"), res)
    shutil.rmtree(dst, ignore_errors=True)
    return ok


def truncation(vintage: int, cutoff: str) -> bool:
    print(f"truncation test, vintage {vintage}, T = {cutoff}")
    dst = truncated_copy(vintage, cutoff.replace("-", ""), f"trunc_{vintage}_{cutoff}")
    build(dst, vintage, "+int_features_at_t")
    res = leakcheck.compare(BASE / "crl.duckdb", dst / "crl.duckdb", "int_features_at_t", f"x.vintage = {vintage} AND x.t_idx <= {config.ym_to_idx(cutoff)}", ["loan_id", "obs_date"])
    return verdict(res, dst)


def label(vintage: int) -> bool:
    print(f"label truncation test, vintage {vintage}: delete all performance after 2019-12")
    dst = truncated_copy(vintage, "201912", f"label_{vintage}")
    build(dst, vintage, "+mart_pd_panel")
    res = leakcheck.compare(BASE / "crl.duckdb", dst / "crl.duckdb", "mart_pd_panel", f"x.vintage = {vintage}", ["loan_id", "obs_date"])
    return verdict(res, dst)


def norm_status(s):
    return s.zfill(2) if s is not None and re.fullmatch(r"[0-9]{1,3}", s) else s


def norm_zb(z):
    return z.zfill(2) if z is not None and re.fullmatch(r"[0-9]{1,2}", z) else z


def reference(vintage: int) -> bool:
    params = config.load_params("real")
    con = config.connect(BASE / "crl.duckdb", BASE / "tmp" / "duck", read_only=True)
    sql: dict[str, list] = {}
    for loan, seq, s, e, t, zb, m in con.execute(
            "select loan_id, episode_seq, start_idx, end_idx, end_type, end_zb_code, modified_in_episode from int_default_episodes where vintage = ? order by 1, 2", [vintage]).fetchall():
        sql.setdefault(loan, []).append((seq, s, e, t, zb, m))
    con.close()
    con = config.connect(":memory:", BASE / "tmp" / "duck")
    src = BASE / "parquet" / "perf" / f"vintage={vintage}" / "data.parquet"
    cur = con.execute(f"SELECT loan_id, period, status, zb_code, mod_flag FROM read_parquet('{src}') ORDER BY loan_id, period")
    loans = episodes = 0
    mism: dict[str, int] = {}

    def check(loan, rows):
        nonlocal loans, episodes
        want = ref_episodes(rows, params)
        got = sql.get(loan, [])
        loans += 1
        episodes += len(want)
        for i in range(max(len(want), len(got))):
            if i >= len(got):
                mism["episode missing in SQL"] = mism.get("episode missing in SQL", 0) + 1
            elif i >= len(want):
                mism["extra episode in SQL"] = mism.get("extra episode in SQL", 0) + 1
            else:
                for name, a, b in zip(("seq", "start", "end", "end_type", "end_zb_code", "modified"), want[i], got[i], strict=True):
                    if a != b:
                        mism[f"field differs: {name}"] = mism.get(f"field differs: {name}", 0) + 1

    cur_loan, rows = None, []
    while True:
        batch = cur.fetchmany(200000)
        if not batch:
            break
        for loan, period, status, zb, mod in batch:
            if loan != cur_loan:
                if cur_loan is not None:
                    check(cur_loan, rows)
                cur_loan, rows = loan, []
            rows.append((int(period[:4]) * 12 + int(period[4:]) - 1, norm_status(status), norm_zb(zb), mod))
    if cur_loan is not None:
        check(cur_loan, rows)
    sql_total = sum(len(v) for v in sql.values())
    print(f"reference check, vintage {vintage}: loans compared={loans}, episodes compared (reference)={episodes}, episodes in SQL={sql_total}, "
          f"mismatches={sum(mism.values())}, by type={mism or 'none'}")
    return not mism and loans > 0 and episodes == sql_total


if __name__ == "__main__":
    cmd, v = sys.argv[1], int(sys.argv[2])
    ok = {"truncation": lambda: truncation(v, sys.argv[3]), "label": lambda: label(v), "reference": lambda: reference(v)}[cmd]()
    sys.exit(0 if ok else 1)
