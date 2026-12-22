"""Build mart_ecl_portfolio and mart_ecl_first_dec (real data: vintage by vintage) and extract them to data/ecl/ (gitignored, loan level).

  python -m crl.memwatch ecl_portfolio -- python -m crl.ecl.portfolio --profile real

The persisted marts of Phases 1-3 are not rebuilt (their upstream views are recreated, which changes no stored row). Only counts are printed.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from crl import config, dbt_run


def ecl_dir(profile: str, root: Path | None = None) -> Path:
    d = config.paths(profile, root)["base"] / "ecl"
    d.mkdir(parents=True, exist_ok=True)
    return d


def json_dir(profile: str) -> Path:
    """Where published tables go: reports/json for real data, data/fixture/reports/json for the fixture (never the tracked files)."""
    d = config.ROOT / "reports" / "json" if profile == "real" else config.data_root(profile) / "reports" / "json"
    d.mkdir(parents=True, exist_ok=True)
    return d


def as_results(pub: dict, **payload) -> dict:
    """A publication of kind `results`: suppressed count cells plus a payload of statistics (no rendering of its own, as lgd_model.json)."""
    return {**pub, "kind": "results", "figure": payload}


def build_marts(profile: str, root: Path | None = None) -> None:
    kw = {"data_dir": root, "db": root / "crl.duckdb" if root else None}
    select = ["run", "--select", "+mart_ecl_portfolio", "+mart_ecl_first_dec", "--exclude", "tag:persisted"]
    try:
        for v in config.vintages(profile):
            dbt_run.run_dbt(select, profile, vintage=v, **kw)
    finally:   # the upstream views were left filtered to one vintage
        dbt_run.run_dbt(["run", "--select", "staging", "intermediate", "--exclude", "tag:persisted"], profile, **kw)


def build_backtest_mart(profile: str, root: Path | None = None) -> None:
    """mart_ecl_backtest_defaults: episodes that start in the 12 months after the reporting date, then extracted to data/ecl/."""
    kw = {"data_dir": root, "db": root / "crl.duckdb" if root else None}
    select = ["run", "--select", "+mart_ecl_backtest_defaults", "--exclude", "tag:persisted"]
    try:
        for v in config.vintages(profile):
            dbt_run.run_dbt(select, profile, vintage=v, **kw)
    finally:
        dbt_run.run_dbt(["run", "--select", "staging", "intermediate", "--exclude", "tag:persisted"], profile, **kw)
    p = config.paths(profile, root)
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)
    out = ecl_dir(profile, root) / "backtest_defaults.parquet"
    con.execute(f"copy (select * from mart_ecl_backtest_defaults order by loan_id, episode_id) to '{out}' (format parquet, compression zstd)")
    print(f"mart_ecl_backtest_defaults[{profile}]: {con.execute('select count(*) from mart_ecl_backtest_defaults').fetchone()[0]:,} episodes")
    con.close()


def extract(profile: str, root: Path | None = None) -> None:
    p = config.paths(profile, root)
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)
    out = ecl_dir(profile, root)
    for table in ("mart_ecl_portfolio", "mart_ecl_first_dec"):
        order = "loan_id, report_date" if table == "mart_ecl_portfolio" else "loan_id"
        con.execute(f"copy (select * from {table} order by {order}) to '{out / (table + '.parquet')}' (format parquet, compression zstd)")
        n, loans = con.execute(f"select count(*), count(distinct loan_id) from {table}").fetchone()
        print(f"{table}[{profile}]: {n:,} rows, {loans:,} loans")
    con.close()


def main(profile: str) -> None:
    build_marts(profile)
    extract(profile)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
