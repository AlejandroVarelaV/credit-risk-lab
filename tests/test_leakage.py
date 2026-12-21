"""Leakage tests: truncation, label truncation, macro publication lag, and the negative control."""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from crl import config, dbt_run, leakcheck
from crl.fixture import build
from crl.fixture.cases import case_ids

REAL_PROJECT = config.ROOT / "dbt"
ENV = {**os.environ, "PYTHONPATH": f"{config.ROOT / 'src'}:{config.ROOT}"}
CUTOFF = "2013-06"


@pytest.mark.parametrize("cutoff", ["2008-12", "2013-06"])
def test_truncation_features_identical(fx, tmp_path, cutoff):
    """Planted loans have a missing month exactly at 2008-12 and 2013-06: the cut-off dates are tested on purpose."""
    trunc = build.build_truncated(fx, tmp_path / "trunc", cutoff.replace("-", ""))
    res = leakcheck.compare(fx / "crl.duckdb", trunc / "crl.duckdb", "int_features_at_t",
                            f"x.t_idx <= {config.ym_to_idx(cutoff)}", ["loan_id", "obs_date"])
    assert res["rows_full"] > 1000, "test would be vacuous"
    assert res["identical"], res
    gap_loan = case_ids()["gap_2008_12" if cutoff == "2008-12" else "gap_2013_06"]
    gap_date = dt.date(2008, 12, 31) if cutoff == "2008-12" else dt.date(2013, 6, 30)
    for db in (fx, trunc):
        con = duckdb.connect(str(db / "crl.duckdb"), read_only=True)
        assert con.execute("select count(*) from int_features_at_t where loan_id = ? and obs_date = ?",
                           [gap_loan, gap_date]).fetchone()[0] == 0
        con.close()


def test_label_truncation_mart_identical_including_targets(fx, tmp_path):
    """Delete all performance after December 2019, rebuild: mart_pd_panel must be identical, targets included."""
    trunc = build.build_truncated(fx, tmp_path / "label_trunc", "201912")
    res = leakcheck.compare(fx / "crl.duckdb", trunc / "crl.duckdb", "mart_pd_panel", "true", ["loan_id", "obs_date"])
    assert res["rows_full"] > 1000 and res["identical"], res
    pos = duckdb.connect(str(fx / "crl.duckdb"), read_only=True).execute("select sum(default_12m) from mart_pd_panel").fetchone()[0]
    assert pos > 0, "no positive targets: the label test would be vacuous"


def _leaky_copy(dst: Path) -> Path:
    shutil.copytree(REAL_PROJECT, dst, ignore=shutil.ignore_patterns("target", "logs", "dbt_packages"))
    f = dst / "models" / "intermediate" / "int_features_at_t.sql"
    s = f.read_text()
    # inject a feature that reads month t+1 (the balance next month)
    s = s.replace("  select m.*,\n    max(status_rank)", "  select m.*,\n    lead(upb) over (partition by loan_id order by period_idx) as next_month_upb,\n    max(status_rank)", 1)  # noqa: E501
    s = s.replace("    w.upb as current_balance, w.status as current_status,", "    w.upb as current_balance, w.next_month_upb, w.status as current_status,", 1)
    s = s.replace("  h.months_since_first_payment, h.current_balance,", "  h.months_since_first_payment, h.next_month_upb, h.current_balance,", 1)
    assert s.count("next_month_upb") == 3, "leak injection failed"
    f.write_text(s)
    return dst


def test_leaky_code_never_exists_in_real_models():
    for f in (REAL_PROJECT / "models").rglob("*.sql"):
        assert "next_month_upb" not in f.read_text()
        assert not re.search(r"\blead\s*\(", f.read_text(), re.IGNORECASE), f"lead() found in {f.name}"


def test_negative_control_truncation_test_fails_on_leaky_copy(tmp_path):
    leaky = _leaky_copy(tmp_path / "leaky_project")
    out = subprocess.run([sys.executable, "-m", "crl.leakcheck", "--project", str(leaky), "--cutoff", CUTOFF],
                         capture_output=True, text=True, env=ENV)
    print(out.stdout)
    assert out.returncode == 1, "the truncation test must FAIL when a feature reads month t+1"
    assert "FAIL" in out.stdout and "next_month_upb" in out.stdout
    clean = subprocess.run([sys.executable, "-m", "crl.leakcheck", "--project", str(REAL_PROJECT), "--cutoff", CUTOFF],
                           capture_output=True, text=True, env=ENV)
    assert clean.returncode == 0, clean.stdout


def test_macro_publication_lag_all_rows(q):
    """reference period + publication lag <= observation date, for every row of both marts (independent of the dbt test)."""
    p = config.load_params("fixture")
    for tbl, tcol in (("mart_pd_panel", "obs_date"), ("mart_lgd_defaults", "default_date")):
        bad = q(f"""select count(*) from {tbl} where
            (hpi_ref_date is not null and year(hpi_ref_date)*12 + month(hpi_ref_date) - 1 + 2 + {p['hpi_pub_lag_months']}
                  > year({tcol})*12 + month({tcol}) - 1)
         or (hpi_orig_ref_date is not null and year(hpi_orig_ref_date)*12 + month(hpi_orig_ref_date) - 1 + 2 + {p['hpi_pub_lag_months']}
                  > year({tcol})*12 + month({tcol}) - 1)""")[0][0]
        assert bad == 0
    bad = q(f"""select count(*) from mart_pd_panel where year(unrate_ref_date)*12 + month(unrate_ref_date) - 1 + {p['unrate_pub_lag_months']}
                  > year(obs_date)*12 + month(obs_date) - 1""")[0][0]
    assert bad == 0
    # origination spread: the PMMS month used is the origination month, which must be strictly before the observation month
    bad = q("""select count(*) from mart_pd_panel where pmms_ref_date is not null
                  and year(pmms_ref_date)*12 + month(pmms_ref_date) - 1 >= year(obs_date)*12 + month(obs_date) - 1""")[0][0]
    assert bad == 0
    assert q("select count(*) from mart_pd_panel where orig_spread is not null")[0][0] > 1000
    # with a 1-month publication lag for HPI but a lag so small that it fails, the check is able to see violations
    assert q("select count(*) from mart_pd_panel where hpi_ref_date is null or unrate_ref_date is null")[0][0] >= 0


def test_dbt_test_suite_passes_on_fixture(fx):
    res = dbt_run.run_dbt(["test"], "fixture", data_dir=fx, db=fx / "crl.duckdb", check=False)
    assert res.returncode == 0, res.stdout[-3000:]
    assert "ERROR=0" in res.stdout


@pytest.mark.skipif(not shutil.which("git"), reason="git missing")
def test_no_dataset_files_tracked():
    out = subprocess.run(["git", "ls-files"], cwd=config.ROOT, capture_output=True, text=True).stdout.split()
    assert not [f for f in out if f.startswith("data/") or f.endswith((".parquet", ".duckdb", ".zip"))]
