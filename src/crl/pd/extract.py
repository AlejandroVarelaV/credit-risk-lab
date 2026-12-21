"""December snapshots of mart_pd_panel -> data/pd/pd_rows.parquet (gitignored, loan level), with the split and the disaster flag.

  python -m crl.pd.extract --profile fixture|real        (real: run it through `python -m crl.memwatch extract -- ...`)

Split: `dev_train`, `dev_holdout` (observation dates dev_first_obs..dev_last_obs; the holdout is chosen by md5(loan_id || ':' || seed) over
loans) and `oot` (oot_first_obs..oot_last_obs). Observation year 2013 is never extracted. Nothing printed here is a row; only counts.
"""
from __future__ import annotations

import argparse
import hashlib

from crl import config

FEATURES_EXTRA = ["current_balance"]


def holdout_bucket(loan_id: str, seed: int) -> int:
    """0..99; same definition as the SQL below (md5 is stable across versions, unlike DuckDB's hash())."""
    return int(hashlib.md5(f"{loan_id}:{seed}".encode()).hexdigest()[:8], 16) % 100


def is_holdout_loan(loan_id: str, seed: int, share: float) -> bool:
    return holdout_bucket(loan_id, seed) < round(share * 100)


def split_sql(pd_params: dict) -> str:
    seed, cut = pd_params["seed"], round(pd_params["holdout_share"] * 100)
    bucket = f"(('0x' || substr(md5(loan_id || ':{seed}'), 1, 8))::bigint % 100)"
    m = "date_trunc('month', obs_date)"  # obs_date is a month-end date; the parameters are month starts
    return f"""case when {m} between date '{pd_params['dev_first_obs']}' and date '{pd_params['dev_last_obs']}'
                   then case when {bucket} < {cut} then 'dev_holdout' else 'dev_train' end
                 when {m} between date '{pd_params['oot_first_obs']}' and date '{pd_params['oot_last_obs']}' then 'oot' end"""


def build_sql(pd_params: dict) -> str:
    cols = ", ".join(f"p.{c}" for c in [*pd_params["candidates"], *pd_params.get("evidence_columns", [])])
    return f"""
with p0 as (select * from mart_pd_panel where is_annual_snapshot and default_12m is not null),
     p as (select *, {split_sql(pd_params)} as split, year(obs_date) * 12 + month(obs_date) - 1 as t from p0),
     d as (select loan_id, year(period) * 12 + month(period) - 1 as period_idx from stg_perf where disaster_flag = 'Y'),
     first_ep as (select p.loan_id, p.obs_date, e.start_idx, coalesce(e.end_idx, 999999) as last_idx
                  from p join int_default_episodes e on e.loan_id = p.loan_id and e.start_idx between p.t + 1 and p.t + 12
                  where p.default_12m = 1 and p.split is not null
                  qualify row_number() over (partition by p.loan_id, p.obs_date order by e.start_idx) = 1),
     flagged as (select f.loan_id, f.obs_date, count(d.loan_id) > 0 as flag
                 from first_ep f left join d on d.loan_id = f.loan_id and d.period_idx between f.start_idx and f.last_idx group by all)
select p.loan_id, p.obs_date, year(p.obs_date) as obs_year, p.split, p.default_12m,
       coalesce(f.flag, false) as disaster_default, p.exit_12m, {cols}
from p left join flagged f using (loan_id, obs_date)
where p.split is not null"""


def out_path(profile: str):
    return config.data_root(profile) / "pd" / "pd_rows.parquet"


def main(profile: str) -> None:
    params = config.load_params(profile)["pd"]
    pth = config.paths(profile)
    con = config.connect(pth["db"], pth["tmp"], read_only=True)
    out = out_path(profile)
    out.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"copy ({build_sql(params)}) to '{out}' (format parquet, compression zstd)")
    n, loans, d = con.execute(f"select count(*), count(distinct loan_id), sum(default_12m) from read_parquet('{out}')").fetchone()
    print(f"extract[{profile}]: {n:,} rows, {loans:,} loans, {d:,} defaults -> {out.relative_to(config.ROOT)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
