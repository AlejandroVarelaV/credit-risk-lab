"""Split definitions and their checks. Pure functions over counts and dates (no rows are returned)."""
from __future__ import annotations

from datetime import date

import duckdb

from crl.pd.extract import out_path

MIN_GROUP = 30


def months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def gap_ok(dev_last_obs: date, oot_first_obs: date, min_gap_months: int) -> bool:
    """True if the first OOT observation is at least min_gap_months after the last development observation."""
    return months_between(dev_last_obs, oot_first_obs) >= min_gap_months


def connect_rows(profile: str):
    con = duckdb.connect(":memory:")
    con.execute(f"create view r as select * from read_parquet('{out_path(profile)}')")
    return con


def split_summary(con) -> list[tuple]:
    return con.execute("""select split, obs_year, count(*), count(distinct loan_id), sum(default_12m),
        count(distinct loan_id) filter (where default_12m = 1), sum(disaster_default::int)
        from r group by 1, 2 order by 1, 2""").fetchall()


def split_totals(con) -> list[tuple]:
    return con.execute("""select split, min(obs_date), max(obs_date), count(*), count(distinct loan_id), sum(default_12m),
        sum(disaster_default::int) from r group by 1 order by 1""").fetchall()


def loans_on_both_sides(con) -> int:
    return con.execute("""select count(*) from (select loan_id from r where split like 'dev%' group by 1
        having count(distinct split) > 1)""").fetchone()[0]


def holdout_loan_count(con) -> int:
    return con.execute("select count(distinct loan_id) from r where split = 'dev_holdout'").fetchone()[0]
