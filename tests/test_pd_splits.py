"""Phase 2 split tests (fixture): gap, no loan on both sides, a pinned holdout, December-only rows, no excluded column."""
from __future__ import annotations

from datetime import date

import duckdb
import pytest

from crl import config
from crl.pd import extract, splits

P = config.load_params("fixture")["pd"]
EXCLUDED = {"vintage", "obs_date_raw", "unrate_lag1", "unrate_ref_date", "hpi_lag1q", "hpi_12m_change", "hpi_ref_date", "hpi_orig_ref_date",
            "hpi_series", "hpi_fallback_national", "label_window_end", "is_annual_snapshot"}
PINNED_HOLDOUT_LOANS = 103      # holdout loans of the fixture with seed 20260101; a silent change of the split definition fails this test
PINNED_DEV_LOANS = 511


@pytest.fixture(scope="module")
def rows(fx):
    con = duckdb.connect(str(fx / "crl.duckdb"), read_only=True)
    df = con.execute(extract.build_sql(P)).df()
    con.close()
    return df


def test_declared_gap_is_at_least_12_months():
    assert splits.gap_ok(date.fromisoformat(P["dev_last_obs"]), date.fromisoformat(P["oot_first_obs"]), P["min_gap_months"])


def test_gap_check_fails_when_oot_starts_too_early():
    assert not splits.gap_ok(date(2012, 12, 1), date(2013, 11, 1), 12)
    assert splits.gap_ok(date(2012, 12, 1), date(2013, 12, 1), 12)


def test_extracted_oot_dates_are_12_months_after_last_dev_date(rows):
    dev_last = rows[rows.split.str.startswith("dev")].obs_date.max()
    oot_first = rows[rows.split == "oot"].obs_date.min()
    assert splits.months_between(dev_last.date(), oot_first.date()) >= P["min_gap_months"]
    assert 2013 not in set(rows.obs_year)


def test_no_loan_on_both_sides_of_the_in_time_split(rows):
    dev = rows[rows.split.str.startswith("dev")]
    assert (dev.groupby("loan_id").split.nunique() == 1).all()


def test_holdout_is_pinned(rows):
    dev = rows[rows.split.str.startswith("dev")]
    assert dev.loan_id.nunique() == PINNED_DEV_LOANS
    assert dev[dev.split == "dev_holdout"].loan_id.nunique() == PINNED_HOLDOUT_LOANS


def test_sql_and_python_split_definitions_agree(rows):
    dev = rows[rows.split.str.startswith("dev")].drop_duplicates("loan_id")
    py = dev.loan_id.map(lambda i: extract.is_holdout_loan(i, P["seed"], P["holdout_share"]))
    assert ((dev.split == "dev_holdout") == py).all()


def test_md5_bucket_is_stable():
    import hashlib
    assert extract.holdout_bucket("abc", 1) == int(hashlib.md5(b"abc:1").hexdigest()[:8], 16) % 100


def test_only_december_snapshots_one_row_per_loan_year(rows):
    assert (rows.obs_date.dt.month == 12).all()
    assert not rows.duplicated(["loan_id", "obs_year"]).any()
    assert rows.default_12m.notna().all()


def test_no_excluded_column_is_extracted(rows):
    assert not (set(rows.columns) & EXCLUDED)
    assert not any(c.startswith(("unrate", "hpi")) for c in rows.columns)
    assert not set(rows.columns) & {"vintage"}
