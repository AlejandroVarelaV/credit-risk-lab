"""Per-vintage runs: the marts hold all vintages and re-running one vintage replaces its rows (no duplicates)."""
from __future__ import annotations

import duckdb

from crl import config, dbt_run
from crl.fixture import build

MARTS = ["mart_pd_panel", "mart_lgd_defaults", "pd_panel_reconciliation", "int_default_episodes"]


def counts(db):
    con = duckdb.connect(str(db), read_only=True)
    out = {t: con.execute(f"select vintage, count(*) from {t} group by 1 order by 1").fetchall() for t in MARTS}
    con.close()
    return out


def test_per_vintage_build_equals_full_build_and_rerun_replaces(fx, tmp_path):
    root = build.copy_data(fx, tmp_path / "pv")
    db = root / "crl.duckdb"
    dbt_run.build("fixture", config.vintages("fixture"), data_dir=root, db=db)
    first = counts(db)
    assert first == counts(fx / "crl.duckdb"), "vintage-by-vintage build must equal the all-at-once build"
    assert [v for v, _ in first["mart_pd_panel"]] == config.vintages("fixture")
    # run vintage 2007 a second and third time: row counts do not change, keys stay unique
    for _ in range(2):
        dbt_run.run_dbt(["run", "--select", "+marts"], "fixture", vintage=2007, data_dir=root, db=db)
    assert counts(db) == first
    res = dbt_run.run_dbt(["test"], "fixture", data_dir=root, db=db, check=False)
    assert res.returncode == 0, res.stdout[-2500:]
    con = duckdb.connect(str(db), read_only=True)
    assert con.execute("select count(*) from (select loan_id, obs_date from mart_pd_panel group by 1,2 having count(*) > 1)").fetchone()[0] == 0
    # a re-run of one vintage replaces identical rows
    con.execute(f"ATTACH '{fx / 'crl.duckdb'}' AS fullb (READ_ONLY)")
    diff = con.execute("select count(*) from (select * from mart_pd_panel except select * from fullb.mart_pd_panel)").fetchone()[0]
    assert diff == 0
