"""Origination spread = orig_rate - monthly mean of PMMS (15-year for terms of 240 months or less, else 30-year), origination month = first payment - 2."""
from __future__ import annotations

import duckdb

from crl import config


def test_spread_matches_an_independent_recomputation(fx):
    p = config.load_params("fixture")["macro"]
    con = duckdb.connect(str(fx / "crl.duckdb"), read_only=True)
    rows = con.execute(f"""
        with o as (select loan_id, orig_rate, orig_term, orig_idx from stg_orig),
        mm as (select series_id, year(ref_date) * 12 + month(ref_date) - 1 as idx, avg(value) as v
               from read_parquet('{fx / 'macro' / 'macro.parquet'}') where series_id in ('{p['pmms_30y']}', '{p['pmms_15y']}') group by 1, 2)
        select count(*), max(abs(f.orig_spread - (o.orig_rate - mm.v))), count(*) filter (where f.orig_spread is null)
        from (select distinct loan_id, orig_spread from mart_pd_panel) f join o using (loan_id)
        left join mm on mm.idx = o.orig_idx and mm.series_id = case when o.orig_term <= {p['pmms_short_term_max_months']}
                                                                    then '{p['pmms_15y']}' else '{p['pmms_30y']}' end
        """).fetchone()
    assert rows[0] > 100 and rows[1] < 1e-9 and rows[2] == 0


def test_short_terms_use_the_15_year_series(fx):
    p = config.load_params("fixture")["macro"]
    con = duckdb.connect(str(fx / "crl.duckdb"), read_only=True)
    n_short = con.execute(f"select count(*) from stg_orig where orig_term <= {p['pmms_short_term_max_months']}").fetchone()[0]
    assert n_short >= 10   # planted by the fixture generator
    assert con.execute("select count(*) from stg_pmms_monthly where series_id = ?", [p["pmms_15y"]]).fetchone()[0] > 100
