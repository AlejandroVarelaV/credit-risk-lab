"""Binning rules on synthetic data: at most 8 bins, at least 5% per regular bin, missing as its own bin, monotone, WoE sign."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from crl.pd import binning


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(7)
    n = 60000
    x = rng.normal(700, 50, n)
    x[rng.random(n) < 0.03] = np.nan
    p = 1 / (1 + np.exp((np.nan_to_num(x, nan=640) - 700) / 25 + 3.5))
    y = (rng.random(n) < p).astype("int64")
    cat = rng.choice(list("ABCDEFGHIJ"), n)
    y = np.where(np.isin(cat, ["A", "B"]), (rng.random(n) < 0.15).astype("int64"), y)
    return pd.DataFrame({"fico": x, "state": cat}), y


def test_numeric_bins_follow_the_rules(data):
    df, y = data
    s = binning.fit_variable("fico", df.fico, y, -1, 8, 0.05)
    assert 2 <= len(s["bins"]) <= 8
    assert s["min_bin_share"] >= 0.05 - 1e-9
    assert s["monotone_ok"] is True
    assert s["missing"][0]["n_raw"] == int(df.fico.isna().sum())          # missing is counted on its own ...
    assert s["missing"][0]["merged_into"] is None and s["missing"][0]["bad_raw"] >= 100   # ... and kept as its own bin (>= 100 defaults)
    assert sum(b["n"] for b in s["bins"]) + s["missing"][0]["n"] == len(df)


def test_woe_positive_means_safer(data):
    df, y = data
    s = binning.fit_variable("fico", df.fico, y, -1, 8, 0.05)
    rates = [b["bad"] / b["n"] for b in s["bins"]]
    woes = [b["woe"] for b in s["bins"]]
    pairs = list(zip(woes, rates, strict=True))
    assert all((w1 > w2) == (r1 < r2) for (w1, r1), (w2, r2) in zip(pairs, pairs[1:], strict=False))
    assert woes[-1] > 0 > woes[0]        # high fico: safer than average


def test_iv_is_non_negative_and_assign_is_consistent(data):
    df, y = data
    s = binning.fit_variable("fico", df.fico, y, -1, 8, 0.05)
    assert s["iv"] > 0
    idx = binning.assign(s, df.fico)
    n = np.bincount(idx, minlength=len(s["bins"]) + 1)
    assert [int(v) for v in n[:-1]] == [b["n"] for b in s["bins"]]
    assert s["woe_ok"] is True


def test_categorical_grouping_and_unseen_category(data):
    df, y = data
    s = binning.fit_variable("state", df.state, y, 0, 8, 0.05)
    assert all(b["n"] / len(df) >= 0.05 - 1e-9 for b in s["bins"])
    idx = binning.assign(s, pd.Series(["A", "ZZ", None]))
    k = len(s["bins"])
    m = s["missing"][0]
    assert idx[1] == idx[2] == (m["merged_into"] if m["merged_into"] is not None else k)    # unseen and missing share the missing bin


def test_correlation_screen_keeps_the_higher_iv():
    specs = {"a": {"iv": 0.5}, "b": {"iv": 0.3}, "c": {"iv": 0.2}}
    rng = np.random.default_rng(0)
    a = rng.normal(size=1000)
    W = pd.DataFrame({"a": a, "b": a + 0.1 * rng.normal(size=1000), "c": rng.normal(size=1000)})
    kept, pairs = binning.correlation_screen(specs, W, 0.6)
    assert kept == ["a", "c"] and [(p["a"], p["b"]) for p in pairs] == [("a", "b")]


def test_discrete_behavioural_keeps_rare_but_strong_categories():
    rng = np.random.default_rng(3)
    n = 400000
    k = rng.choice([0, 1, 2, 3, 4, 5], n, p=[0.90, 0.05, 0.025, 0.015, 0.007, 0.003])
    p = np.array([0.01, 0.10, 0.25, 0.3, 0.2, 0.4])[k]          # category 4 breaks monotonicity: pooled with its neighbour
    y = (rng.random(n) < p).astype("int64")
    s = binning.fit_discrete("n_30plus_12m", pd.Series(k), y, 1, 100, 100, 8)
    assert len(s["bins"]) >= 3                                     # the 5%-of-rows rule would have given 2 bins
    assert s["min_bin_defaults"] >= 100 and s["min_bin_nondefaults"] >= 100
    assert s["monotone_ok"] is True and s["woe_ok"] is True
    assert sum(b["n"] for b in s["bins"]) == n


def test_discrete_with_too_few_defaults_collapses_instead_of_breaking_the_rule():
    y = np.zeros(1000, dtype="int64")
    y[:50] = 1                                                     # 50 defaults in total: no bin can hold 100
    s = binning.fit_discrete("modified_flag", pd.Series(np.r_[np.zeros(900), np.ones(100)]), y, 1, 100, 100, 8)
    assert len(s["bins"]) == 1


def test_small_missing_bin_is_merged_into_the_nearest_rate_bin():
    rng = np.random.default_rng(5)
    n = 100000
    x = rng.normal(700, 50, n)
    x[:40] = np.nan                                                # 40 rows: far fewer than 100 defaults
    p = 1 / (1 + np.exp((np.nan_to_num(x, nan=700) - 700) / 25 + 3.5))
    y = (rng.random(n) < p).astype("int64")
    s = binning.fit_variable("fico", pd.Series(x), y, -1, 8, 0.05)
    m = s["missing"][0]
    assert m["merged_into"] is not None and m["n"] == 0 and m["n_raw"] == 40
    idx = binning.assign(s, pd.Series([np.nan]))
    assert idx[0] == m["merged_into"] and abs(m["woe"] - s["bins"][m["merged_into"]]["woe"]) < 1e-12
    assert sum(b["n"] for b in s["bins"]) == n


def test_dti_has_two_missing_bins_split_by_harp():
    rng = np.random.default_rng(9)
    n = 200000
    harp = rng.random(n) < 0.12
    dti = rng.normal(38, 10, n)
    dti[harp] = np.nan
    other_missing = (~harp) & (rng.random(n) < 0.03)
    dti[other_missing] = np.nan
    p = np.where(harp, 0.01, 0.02) + np.where(other_missing, 0.03, 0.0) + 0.0005 * np.nan_to_num(dti - 38)
    y = (rng.random(n) < np.clip(p, 0.001, 0.5)).astype("int64")
    h = pd.Series(np.where(harp, "Y", "N"))
    s = binning.fit_variable("dti", pd.Series(dti), y, 1, 8, 0.05, h, "Y")
    assert [m["name"] for m in s["missing"]] == ["missing, other", "missing, HARP"]
    assert all(m["merged_into"] is None for m in s["missing"])
    assert s["missing"][1]["n"] == int(harp.sum()) and s["missing"][0]["n"] == int(other_missing.sum())
    W = binning.woe_matrix({"dti": s}, pd.DataFrame({"dti": dti, "harp_indicator": h}), "harp_indicator")
    assert W["dti"][harp].nunique() == 1 and W["dti"][other_missing].nunique() == 1
    assert W["dti"][harp].iloc[0] != W["dti"][other_missing].iloc[0]


def test_channel_codes_collapse_to_third_party_and_missing_stays_missing():
    import duckdb

    from crl import config
    from crl.pd import data

    collapse = config.load_params("fixture")["pd"]["collapse_categories"]
    expr = data.collapse_expr("channel", collapse)
    rows = duckdb.sql(f"select {expr} from (values ('R'), ('B'), ('C'), ('T'), (NULL)) t(channel)").fetchall()
    assert [r[0] for r in rows] == ["R", "third party", "third party", "third party", None]
    assert data.collapse_expr("fico", collapse) == "fico"


def test_binning_loader_applies_the_same_category_groups(tmp_path, monkeypatch):
    import duckdb

    from crl.pd import run_binning

    f = tmp_path / "rows.parquet"
    duckdb.sql(f"copy (select 'L' || i as loan_id, 2005 as obs_year, 0 as default_12m, false as disaster_default, 'dev_train' as split, c as channel "
               f"from (values (1, 'R'), (2, 'B'), (3, 'C'), (4, 'T'), (5, NULL)) t(i, c)) to '{f}' (format parquet)")
    monkeypatch.setattr(run_binning, "out_path", lambda profile: f)
    df = run_binning.load_split("fixture", "dev_train", ["channel"])
    assert sorted(df["channel"].dropna().unique()) == ["R", "third party"] and int(df["channel"].isna().sum()) == 1


def test_a_category_no_bin_knows_is_an_error_not_a_missing_value():
    import pandas as pd

    from crl.pd import binning

    spec = {"kind": "categorical", "bins": [{"cats": ["R"], "woe": 0.1}, {"cats": ["B", "C"], "woe": -0.1}],
            "missing": [{"name": "missing", "woe": 0.0, "merged_into": None}], "missing_names": ["missing"]}
    ok = pd.DataFrame({"channel": pd.Categorical(["R", "B", None])})
    assert binning.woe_matrix({"channel": spec}, ok)["channel"].tolist() == pytest.approx([0.1, -0.1, 0.0], abs=1e-6)
    with pytest.raises(ValueError, match="no bin knows"):
        binning.woe_matrix({"channel": spec}, pd.DataFrame({"channel": pd.Categorical(["R", "T"])}))
