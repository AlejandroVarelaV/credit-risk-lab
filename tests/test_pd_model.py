"""Phase 2 model logic on generated data: points formula, sign rule, calibration, rating scale, constraints, tuning folds, bootstrap, PSI, publication."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
from scipy.special import expit
from sklearn.metrics import roc_auc_score

from crl import config, publish
from crl.pd import binning, psi, scorecard, validate, xgb

P = config.load_params("fixture")["pd"]


@pytest.fixture(scope="module")
def toy():
    rng = np.random.default_rng(11)
    n = 120000
    year = rng.choice(np.arange(2005, 2013), n)
    a, b = rng.normal(size=n), rng.normal(size=n)
    lin = -4.2 + 0.8 * a + 0.5 * b + 0.3 * (year == 2008)
    y = (rng.random(n) < expit(lin)).astype("int64")
    df = pd.DataFrame({"a": a, "b": b, "year": year, "y": y})
    return df


def test_points_formula_600_at_50_to_1_and_20_to_double():
    factor = P["pdo"] / np.log(2)
    offset = P["base_points"] - factor * np.log(P["base_odds"])
    score = lambda pd_: offset - factor * np.log(pd_ / (1 - pd_))  # noqa: E731
    assert score(1 / 51) == pytest.approx(600, abs=1e-9)                # odds 50:1 good:bad
    odds = lambda pd_: (1 - pd_) / pd_  # noqa: E731
    p2 = 1 / (1 + 2 * odds(1 / 51))                                     # odds doubled
    assert score(p2) - score(1 / 51) == pytest.approx(20, abs=1e-9)


def test_bin_points_add_up_to_the_score_and_signs_are_negative(toy):
    y = toy.y.to_numpy()
    specs, W = {}, {}
    for v in ("a", "b"):
        binning.NUMERIC.append(v) if v not in binning.NUMERIC else None
        specs[v] = binning.fit_variable(v, toy[v], y, 1, 8, 0.05)
        W[v] = binning.woe_vector(specs[v])[binning.assign(specs[v], toy[v])]
    W = pd.DataFrame(W)
    fit, dropped = scorecard.select_variables(W, y, P)
    assert dropped == [] and all(fit["coef"][v] < 0 for v in fit["variables"])
    shift = scorecard.solve_shift(scorecard.raw_logit(fit, W), toy.year.to_numpy(), 0.02)
    table, pts = scorecard.points_table(fit, specs, P, shift)
    score = scorecard.score_points(fit, specs, W, shift, P)
    by = {(r["variable"], r["index"]): r["points"] for r in table}
    total = sum(np.array([by[(v, i)] for i in binning.assign(specs[v], toy[v])]) for v in fit["variables"])
    assert np.allclose(total, score, atol=1e-6)
    assert pts["n_vars"] == 2


def test_wrong_sign_variable_is_dropped_not_forced(toy):
    y = toy.y.to_numpy()
    cols = {}
    for v in ("a", "b"):
        s = binning.fit_variable(v, toy[v], y, 1, 8, 0.05)
        cols[v] = binning.woe_vector(s)[binning.assign(s, toy[v])]
    W = pd.DataFrame({"a": cols["a"], "inverted_b": -cols["b"]})        # a WoE column with the wrong orientation: positive coefficient
    fit, dropped = scorecard.select_variables(W, y, P)
    assert [d["variable"] for d in dropped] == ["inverted_b"] and dropped[0]["reason"] == "wrong sign"
    assert fit["variables"] == ["a"] and fit["coef"]["a"] < 0


def test_shift_hits_the_long_run_rate_which_is_the_mean_of_annual_rates(toy):
    years, y = toy.year.to_numpy(), toy.y.to_numpy()
    rate = scorecard.long_run_rate(years, y)
    annual = [y[years == k].mean() for k in np.unique(years)]
    assert rate == pytest.approx(np.mean(annual)) and rate != pytest.approx(y.mean(), abs=1e-9)
    z = np.log(0.01 / 0.99) + toy.a.to_numpy()
    shift = scorecard.solve_shift(z, years, rate)
    assert np.sum(scorecard.year_weights(years) * expit(z + shift)) == pytest.approx(rate, abs=1e-9)


def test_rating_scale_edges_geometric_and_merge_rule():
    e = scorecard.grade_edges(P)
    assert len(e) == P["grade_boundaries"] and e[0] == pytest.approx(P["grade_pd_min"]) and e[-1] == pytest.approx(P["grade_pd_max"])
    assert np.allclose(e[1:] / e[:-1], (e[-1] / e[0]) ** (1 / (len(e) - 1)))
    rng = np.random.default_rng(2)
    pds = np.exp(rng.normal(np.log(0.02), 1.2, 50000))
    years = rng.choice(np.arange(2005, 2013), len(pds))
    sc = scorecard.build_scale(pds, years, P)
    share = np.bincount(scorecard.grade_of(pds, sc["edges"]), minlength=len(sc["edges"]) + 1) / len(pds)
    assert share.min() >= P["min_grade_share"] and 2 <= len(share) <= 9


def test_xgboost_monotone_constraints_hold_and_folds_are_expanding(monkeypatch):
    rng = np.random.default_rng(5)
    n = 30000
    X = pd.DataFrame({"fico": rng.normal(700, 50, n), "ltv": rng.uniform(30, 100, n), "free": rng.normal(size=n)})
    year = rng.choice(np.arange(2005, 2013), n)
    y = (rng.random(n) < expit(-3 - 0.02 * (X.fico - 700) + 0.02 * (X.ltv - 70) + 0.5 * np.sin(X.free * 3))).astype(int).to_numpy()
    p = {**P, "monotone": {"fico": -1, "ltv": 1}, "xgb": {**P["xgb"], "tune_validation_years": [2010, 2011],
                                                               "search": {**P["xgb"]["search"], "n_configs": 2}, "num_boost_round": 30}}
    seen = []
    real = xgb.train

    def spy(Xa, ya, hp, mono, xp, rounds, Xv=None, yv=None):
        seen.append((Xa.index.max() if False else len(Xa), None if Xv is None else len(Xv)))
        return real(Xa, ya, hp, mono, xp, rounds, Xv, yv)
    monkeypatch.setattr(xgb, "train", spy)
    t = xgb.tune(X, y, year, list(X.columns), p)
    assert len(seen) == 2 * 2 and t["best"]["rounds"] >= 1
    assert seen[0][0] == int((year < 2010).sum()) and seen[0][1] == int((year == 2010).sum())      # train earlier years, validate the next
    m = real(X, y, t["best"]["params"], xgb.constraints(list(X.columns), p["monotone"]), p["xgb"], 30)
    grid = pd.DataFrame({"fico": np.linspace(560, 840, 40), "ltv": 70.0, "free": 0.0})
    assert np.all(np.diff(xgb.predict(m, grid)) <= 1e-12)
    grid = pd.DataFrame({"fico": 700.0, "ltv": np.linspace(30, 100, 40), "free": 0.0})
    assert np.all(np.diff(xgb.predict(m, grid)) >= -1e-12)


def test_bootstrap_is_seeded_by_loan_and_matches_sklearn():
    rng = np.random.default_rng(1)
    n = 20000
    loan = rng.integers(0, 4000, n)
    y = (rng.random(n) < 0.05).astype(int)
    s = np.round(rng.normal(size=n) + 0.8 * y, 1)
    a = validate.discrimination(s, y, loan, 60, 7)
    assert a == validate.discrimination(s, y, loan, 60, 7)
    assert a["auc"] == pytest.approx(roc_auc_score(y, s)) and a["auc_ci"][0] <= a["auc"] <= a["auc_ci"][1]
    # one loan = many identical rows: resampling loans widens the interval compared with resampling rows
    clustered = validate.discrimination(np.repeat(s[:2000], 10), np.repeat(y[:2000], 10), np.repeat(np.arange(2000), 10), 60, 7)
    rows = validate.discrimination(np.repeat(s[:2000], 10), np.repeat(y[:2000], 10), np.arange(20000), 60, 7)
    assert clustered["auc_ci"][1] - clustered["auc_ci"][0] > rows["auc_ci"][1] - rows["auc_ci"][0]


def test_jeffreys_and_binomial_values():
    from scipy import stats
    assert validate.jeffreys(0, 100)[0] == 0.0 and validate.jeffreys(100, 100)[1] == 1.0
    lo, hi = validate.jeffreys(10, 100)
    assert lo == pytest.approx(stats.beta.ppf(0.025, 10.5, 90.5)) and hi == pytest.approx(stats.beta.ppf(0.975, 10.5, 90.5))
    assert validate.binomial_p(10, 100, 0.1) == pytest.approx(1.0) and validate.binomial_p(30, 100, 0.1) < 1e-6


def test_psi_identical_is_zero_and_shift_is_large():
    rng = np.random.default_rng(3)
    ref = pd.Series(rng.normal(size=50000))
    spec = psi.reference_bins(ref)
    assert psi.psi_value(spec, ref, ref) == pytest.approx(0)
    assert psi.band(psi.psi_value(spec, ref, ref + 2)) == "large" and psi.band(0.05) == "stable"
    flag = pd.Series(rng.choice([0, 0, 0, 0, 0, 0, 0, 0, 0, 1], 50000))          # mostly zeros: deciles would collapse
    assert psi.psi_value(psi.reference_bins(flag), flag, pd.Series(np.ones(5000))) > 0.25


def test_roc_bins_hold_enough_defaults_and_end_at_one():
    rng = np.random.default_rng(4)
    n = 60000
    y = (rng.random(n) < 0.03).astype(int)
    r = validate.roc_bins(rng.normal(size=n) + y, y, rng.integers(0, 20000, n), 20)
    assert all(b["defaults"] >= 100 for b in r["bins"]) and r["roc"][-1] == [1.0, 1.0]


def test_pd_publications_keep_the_rule_and_hold_no_loan_level_data():
    root = config.paths("fixture")["base"] / "reports" / "json"
    files = sorted(root.glob("pd_*.json")) if root.exists() else []
    if not files:
        pytest.skip("run `make pd-fixture` first")
    for f in files:
        pub = json.loads(f.read_text())
        assert publish.check(pub) == [] and pub["title"] and pub["alt"]
        text = f.read_text()
        assert "loan_id" not in text and "loan_idx" not in text and f.stat().st_size < 1_000_000


def test_readme_and_titles_read_the_result_files():
    res = json.loads((config.ROOT / "reports" / "json" / "pd_results.json").read_text())["figure"]
    readme = (config.ROOT / "README.md").read_text()
    m = res["metrics"]["scorecard"]["oot_all"]
    assert f"{m['gini']:.3f} ({m['gini_ci'][0]:.3f}-{m['gini_ci'][1]:.3f})" in readme
    roc = json.loads((config.ROOT / "reports" / "json" / "pd_roc.json").read_text())
    assert f"AUC {m['auc']:.3f}" in roc["title"] and roc["title"] in roc["alt"]


def test_paired_gini_difference_is_zero_for_the_same_model_and_positive_for_a_better_one():
    rng = np.random.default_rng(3)
    n = 4000
    loan = np.repeat(np.arange(n // 2), 2)
    signal = rng.normal(size=n)
    y = (rng.random(n) < 1 / (1 + np.exp(-(2 * signal - 3)))).astype(int)
    weak = signal + rng.normal(scale=2.0, size=n)
    same = validate.paired_gini_difference(weak, weak, y, loan, 200, 7)
    assert same["difference"] == 0 and same["ci"] == [0.0, 0.0]
    better = validate.paired_gini_difference(weak, signal, y, loan, 200, 7)
    assert better["difference"] > 0 and better["ci"][0] > 0
    again = validate.paired_gini_difference(weak, signal, y, loan, 200, 7)
    assert again == better                                           # fixed seed: the same resamples every time


def test_sign_path_names_the_variable_that_flips_the_coefficient():
    rng = np.random.default_rng(5)
    n = 20000
    a = rng.normal(size=n)
    b = a + rng.normal(scale=0.5, size=n)                           # b tracks a, so alone it looks protective, but given a it pushes risk up
    y = (rng.random(n) < expit(-2.5 * a + 1.0 * b - 1.0)).astype(int)
    path = scorecard.sign_path(pd.DataFrame({"a": a, "b": b}), y, "b", ["a"])
    assert path["alone"] < 0 and path["wrong_sign_with"] == ["a"]


def test_readable_group_labels():
    from crl.pd.pd_publish import readable

    pct = {"kind": "numeric", "splits": [36.8733, 48.7023], "bins": [{}, {}, {}]}
    assert [readable("updated_ltv", pct, i)[0] for i in range(3)] == ["under 36.9%", "36.9-48.7%", "48.7% or more"]
    fico = {"kind": "numeric", "splits": [656.5, 692.5], "bins": [{}, {}, {}]}
    assert [readable("fico", fico, i)[0] for i in range(3)] == ["under 657", "657-692", "693 or more"]
    delinq = {"kind": "numeric", "categories": [[0.0], [1.0], [2.0, 3.0, 99.0]], "bins": [{}, {}, {}]}
    assert [readable("worst_status_12m", delinq, i)[0] for i in range(3)] == ["0", "1", "2 or more"]
    state = {"kind": "categorical", "bins": [{"cats": list("ABCDE")}]}
    assert readable("state", state, 0, {0: ["TX", "CO", "IA", "AK", "VT"]}) == ("Group 1: TX, CO, IA and 2 more", ["TX", "CO", "IA", "AK", "VT"])
    miss = {"kind": "numeric", "splits": [1.0], "bins": [{}, {}], "missing": [{"name": "missing"}]}
    assert readable("dti", miss, 2)[0] == "missing"
