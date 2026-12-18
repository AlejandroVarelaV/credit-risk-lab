"""Independent plain-Python implementation of the default-episode definition, compared with the SQL on every fixture loan."""
from __future__ import annotations

import duckdb

from crl import config
from crl.reference import ref_episodes

P = config.load_params("fixture")


def test_sql_episodes_match_reference_on_all_fixture_loans(fx):
    con = duckdb.connect(str(fx / "crl.duckdb"), read_only=True)
    perf = con.execute("select loan_id, period_idx, status, zb_code, mod_flag from stg_perf order by loan_id, period_idx").fetchall()
    by_loan: dict[str, list] = {}
    for loan, idx, st, zb, mod in perf:
        by_loan.setdefault(loan, []).append((idx, st, zb, mod))
    sql = {}
    for loan, seq, s, e, t, zb, m in con.execute(
            "select loan_id, episode_seq, start_idx, end_idx, end_type, end_zb_code, modified_in_episode from int_default_episodes "
            "order by 1, 2").fetchall():
        sql.setdefault(loan, []).append((seq, s, e, t, zb, m))
    ref_types = set()
    for loan, rows in by_loan.items():
        want = ref_episodes(rows, P)
        ref_types |= {e[3] for e in want}
        assert sql.get(loan, []) == want, loan
    # coverage, not totals: every episode end type and every LGD outcome occurs in the compared population
    assert ref_types == {"cured", "terminated", "censored", "open"}, ref_types
    outcomes = {r[0] for r in con.execute("select distinct outcome from mart_lgd_defaults").fetchall()}
    assert outcomes == {"liquidated", "prepaid", "cured", "censored", "unresolved"}, outcomes
