"""Build mart_lgd_features (real data: vintage by vintage) and extract one row per episode to data/lgd/lgd_rows.parquet (gitignored).

  python -m crl.memwatch lgd_build -- python -m crl.lgd.build --profile real

The other marts are not rebuilt. Only counts are printed.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from crl import config, dbt_run

COLUMNS = ["outcome", "loss_status", "months_to_resolution", "zb_removal_upb", "mi_recoveries", "net_sales_proceeds",
           "non_mi_recoveries", "total_expenses", "covid_overlap"]


def build_mart(profile: str, root: Path | None = None) -> None:
    kw = {"data_dir": root, "db": root / "crl.duckdb" if root else None}
    select = ["run", "--select", "+mart_lgd_features", "--exclude", "tag:persisted", "mart_lgd_defaults"]
    try:
        for v in config.vintages(profile):
            dbt_run.run_dbt(select, profile, vintage=v, **kw)
    finally:   # the upstream views were left filtered to one vintage
        dbt_run.run_dbt(["run", "--select", "staging", "intermediate", "--exclude", "tag:persisted"], profile, **kw)
    res = dbt_run.run_dbt(["test", "--select", "mart_lgd_features"], profile, **kw)
    print(res.stdout.strip().splitlines()[-1])


def rows_path(profile: str, root: Path | None = None) -> Path:
    return config.paths(profile, root)["base"] / "lgd" / "lgd_rows.parquet"


def extract(profile: str, root: Path | None = None) -> None:
    p = config.paths(profile, root)
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)
    out = rows_path(profile, root)
    out.parent.mkdir(parents=True, exist_ok=True)
    n_def, n_feat = (con.execute(f"select count(*) from {t}").fetchone()[0] for t in ("mart_lgd_defaults", "mart_lgd_features"))
    cols = ", ".join(f"d.{c}" for c in COLUMNS)
    # disaster_episode: the flag is Y in at least one month of the (merged) episode, as in Phase 1. Used for reporting only.
    con.execute(f"""copy (
        with d as (select loan_id, year(period) * 12 + month(period) - 1 as period_idx from stg_perf where disaster_flag = 'Y'),
             x as (select m.loan_id, m.episode_id, count(d.loan_id) > 0 as disaster_episode from int_episode_merged m
                   left join d on d.loan_id = m.loan_id and d.period_idx between m.start_idx and coalesce(m.end_idx, 999999)
                   group by m.loan_id, m.episode_id)
        select f.*, {cols}, x.disaster_episode
        from mart_lgd_features f join mart_lgd_defaults d using (loan_id, episode_id) join x using (loan_id, episode_id)
        order by loan_id, episode_id) to '{out}' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*) from read_parquet('{out}')").fetchone()[0]
    con.close()
    if not n == n_def == n_feat:
        raise SystemExit(f"row counts differ: mart {n_def}, features {n_feat}, joined {n}")
    print(f"lgd extract[{profile}]: {n:,} episodes")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    a = ap.parse_args()
    build_mart(a.profile)
    extract(a.profile)
