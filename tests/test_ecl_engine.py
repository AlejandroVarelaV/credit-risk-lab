# ruff: noqa: E501
"""The ECL engine on invented loans, and the arithmetic identities of the published ECL results. No loan-level data is read."""
from __future__ import annotations

import json
import subprocess

import numpy as np
import pandas as pd
import pytest

from crl import config
from crl.ecl import engine, lgd_roll
from crl.ecl.report import markdown

JSON = config.ROOT / "reports" / "json"
GAMMA = np.linspace(-5.4, -3.6, engine.BANDS)
PREPAY = np.full(engine.BANDS, 0.15)


def run(z=-4.8, b0=200_000.0, rate=0.06, months=300, band=3, macro=None, scale=1.0, years=30):
    macro = np.full(engine.YEARS, -0.1) if macro is None else macro
    return engine.masses(np.array([z]), np.array([b0]), np.array([rate / 12]), np.array([months]), np.array([band]), macro, GAMMA, PREPAY, years, scale)


def test_annuity_starts_at_the_balance_and_amortises_to_zero():
    b = lambda t: float(engine.balance_before(np.array([200_000.0]), np.array([0.005]), np.array([300]), np.array([t]))[0])  # noqa: E731
    assert b(0) == pytest.approx(200_000.0)
    assert b(300) == 0.0 and b(301) == 0.0
    path = [b(t) for t in range(0, 301)]
    assert all(x >= y for x, y in zip(path, path[1:], strict=False))
    # first payment of a 6% / 300 month annuity: interest 1,000, payment 1,288.60
    assert b(1) == pytest.approx(200_000 * 1.005 - 1288.6, abs=0.2)


def test_zero_rate_does_not_divide_by_zero():
    out = engine.balance_before(np.array([120.0]), np.array([0.0]), np.array([12]), np.array([6]))
    assert np.isfinite(out).all() and 0 < out[0] < 120


def test_no_default_risk_gives_no_ecl():
    W, A, H = run(z=-60.0)
    assert W.sum() < 1e-12 and A.sum() < 1e-6 and H.max() < 1e-12


def test_default_mass_is_a_probability_and_survival_is_monotone():
    W, A, H = run()
    assert (W >= 0).all() and (A >= 0).all()
    assert W.sum() < 1.0
    assert ((H > 0) & (H < 1)).all()
    # more years of exposure never lower the cumulative default mass
    assert np.all(np.diff(np.cumsum(W[0])) >= 0)


def test_discounted_exposure_mass_is_below_the_balance_times_the_default_mass():
    W, A, _ = run()
    assert A.sum() < 200_000.0 * W.sum()


def test_a_loan_cannot_default_after_its_maturity():
    W, _, _ = run(months=24, years=5)
    assert W[0, 2:].sum() == 0.0 and W[0, :2].sum() > 0


def test_faster_prepayment_lowers_lifetime_default_mass():
    slow, fast = run(scale=0.5)[0].sum(), run(scale=1.5)[0].sum()
    assert fast < run()[0].sum() < slow


def test_a_higher_macro_term_raises_the_first_year_pd():
    low = run(macro=np.full(engine.YEARS, -0.5))[2][0, 0]
    high = run(macro=np.full(engine.YEARS, 0.5))[2][0, 0]
    assert high > low


SAT = {"coef": {"const": -0.2, "unrate_change_12m": 0.16, "hpi_change_12m_state": -0.027}, "macro_mean": {"unrate_change_12m": 0.34, "hpi_change_12m_state": -1.9}}


def path(unemployment: float = 4.0, hpi_growth: float = 0.02) -> engine.Path:
    rows = []
    for q in range(2017 * 4, 2022 * 4):
        y, k = divmod(q, 4)
        scenario = "history" if q <= 2018 * 4 + 3 else "baseline"
        rows.append({"scenario": scenario, "quarter": f"{y}Q{k + 1}", "unemployment": unemployment + (0.3 * (q - 2018 * 4) if q > 2018 * 4 + 3 else 0), "hpi": 100 * (1 + hpi_growth) ** (q / 4)})
    return engine.Path(pd.DataFrame(rows), "baseline")


def test_macro_terms_revert_linearly_to_the_long_run_term_and_stay_there():
    m, m_lr = engine.macro_terms(path(), SAT, 2018, 2)
    expected_lr = -0.2 + 0.16 * 0.34 - 0.027 * -1.9
    assert m_lr == pytest.approx(expected_lr)
    # years 4 and 5: equal steps from year 3 to the long run
    step = (m_lr - m[2]) / 2
    assert m[3] == pytest.approx(m[2] + step) and m[4] == pytest.approx(m_lr)
    assert (m[4:] == pytest.approx(m_lr))


def flat(shock_u: float = 0.0, shock_h: float = 0.0) -> engine.Path:
    rows = [{"scenario": "history" if y == 2018 else "baseline", "quarter": f"{y}Q{k}", "unemployment": 4.0, "hpi": 100.0} for y in (2018, 2019) for k in (1, 2, 3, 4)]
    return engine.Path(pd.DataFrame(rows), "baseline", shock_u, shock_h)


def test_a_parallel_shock_moves_the_scenario_years_only():
    shocked, base = flat(2.0, -0.1), flat()
    q = engine.quarter_index("2019Q1")
    assert shocked.unemployment[q] == pytest.approx(6.0) and shocked.hpi[q] == pytest.approx(90.0)
    assert base.unemployment[q] == 4.0 and base.hpi[q] == 100.0
    assert shocked.unemployment[engine.quarter_index("2018Q1")] == 4.0  # history is not shocked


def test_severe_scale_is_at_least_one_and_hits_the_target():
    lgd = np.array([0.05, 0.10, 0.20])
    weight = np.ones(3)
    assert engine.scale_to_target(lgd, weight, 0.01) == 1.0
    k = engine.scale_to_target(lgd, weight, 0.30)
    assert k > 1 and np.mean(np.minimum(1, k * lgd)) == pytest.approx(0.30, abs=1e-6)


def params():
    return config.load_params("real")


def rows(**changes):
    base = {"fico": 720.0, "ltv": 80.0, "mi_pct": 0.0, "orig_rate_check": 4.5, "orig_spread": 0.5, "occupancy": "P", "purpose": "P", "property_type": "SF", "state": "CA", "modified_flag": 0}
    return pd.DataFrame([{**base, **changes}])


def test_unknown_state_fails_loudly_and_never_echoes_the_value():
    with pytest.raises(ValueError, match="state code") as err:
        lgd_roll.static_frame(rows(state="ZZ"), params())
    assert "ZZ" not in str(err.value)


def test_unknown_category_fails_loudly():
    with pytest.raises(ValueError, match="category"):
        lgd_roll.static_frame(rows(purpose="Q"), params())


# ---- identities of the published results (skipped where the files are not there)
def load(name: str) -> dict:
    path = JSON / f"{name}.json"
    if not path.exists():
        pytest.skip(f"{name}.json is not built")
    return json.loads(path.read_text())["figure"]


def test_weights_sum_to_one_and_the_weighted_ecl_is_the_weighted_sum():
    r = load("ecl_results")
    assert sum(r["weights"].values()) == pytest.approx(1.0)
    for stage in ("stage1", "stage2", "stage3", "total"):
        assert r["weighted"][stage] == pytest.approx(sum(r["weights"][s] * r["scenarios"][s]["ecl"][stage] for s in r["weights"]), rel=1e-9)
    for s in r["scenarios"].values():
        assert s["ecl"]["total"] == pytest.approx(s["ecl"]["stage1"] + s["ecl"]["stage2"] + s["ecl"]["stage3"], rel=1e-9)
    assert r["severe_scale"]["k"] >= 1.0


def test_the_ecl_rises_from_baseline_to_adverse_to_severely_adverse():
    r = load("ecl_results")["scenarios"]
    assert r["baseline"]["ecl"]["total"] < r["adverse"]["ecl"]["total"] < r["severely_adverse"]["ecl"]["total"]


def test_the_grid_centre_is_the_headline_and_the_grid_is_monotone_in_each_shock():
    g, r = load("ecl_grid"), load("ecl_results")
    w = np.array(g["weighted"])
    assert w[0, 0] == pytest.approx(r["weighted"]["total"], rel=1e-12) and g["centre"] == pytest.approx(w[0, 0], rel=1e-12)
    assert (np.diff(w, axis=0) >= 0).all() and (np.diff(w, axis=1) >= 0).all()


def test_prepayment_sensitivity_is_ordered_and_contains_the_headline():
    p = load("ecl_results")["prepayment"]
    assert p["0.5"]["total"] > p["1.0"]["total"] > p["1.5"]["total"]
    assert p["1.0"]["total"] == pytest.approx(load("ecl_results")["weighted"]["total"], rel=1e-9)


def test_the_baseline_term_structure_has_no_jump_where_the_scenario_ends():
    ts = load("ecl_results")["term_structure"]
    m = np.array(ts["macro_term"])
    steps = np.abs(np.diff(m))
    assert steps.max() < 0.25  # no single year moves the log-odds by more than a quarter
    assert m[-1] == pytest.approx(ts["m_lr"])


def test_the_year_adjusted_curve_is_reported_beside_the_raw_one():
    c = load("ecl_results")["curves"]
    assert len(c["raw_hazard"]) == len(c["adjusted_hazard"]) == len(c["age_first"]) and c["year_effects"]["2005"] == 0.0


def test_the_report_builder_renders_the_subset_of_markdown_the_sections_use():
    html = markdown("## Title\n\ntext with `code` and **bold**\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- one\n  more\n- two\n")
    assert "<h3>Title</h3>" in html and "<code>code</code>" in html and "<strong>bold</strong>" in html
    assert html.count("<li>") == 2 and "<td>2</td>" in html


def test_every_number_in_the_report_comes_from_a_result_file():
    """The report builder takes no number from outside reports/json: it must not hold a literal figure of the ECL."""
    source = (config.ROOT / "src" / "crl" / "ecl" / "report.py").read_text()
    for forbidden in ("152.9", "117.0", "374.7", "1,804", "1,059", "1.92", "0.920"):
        assert forbidden not in source


def test_phase_2_and_3_result_files_and_figures_are_byte_identical_to_the_baseline(tmp_path):
    """Only reports/json/pd_*.json, lgd_*.json and the figures of those names: the README and the other files are allowed to change."""
    baseline = config.ROOT / "data" / "ecl" / "baseline_hashes.txt"
    if not baseline.exists():
        pytest.skip("no baseline hash list on this machine")
    prefixes = ("reports/json/pd_", "reports/json/lgd_", "reports/figures/pd_", "reports/figures/lgd_")
    kept = [ln for ln in baseline.read_text().splitlines() if ln.split(maxsplit=1)[1].lstrip("*").startswith(prefixes)]
    assert len(kept) >= 30, "the baseline holds fewer Phase 2 and 3 files than expected: the test would be vacuous"
    listing = tmp_path / "phase23.txt"
    listing.write_text("\n".join(kept) + "\n")
    done = subprocess.run(["sha256sum", "-c", "--quiet", str(listing)], cwd=config.ROOT, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout[:500]


def test_a_wrong_sign_stops_real_data_only(capsys):
    from crl.ecl.satellite import sign_gate

    assert sign_gate("real", ["unrate_change_12m"]) == 4 and "STOP" in capsys.readouterr().out
    assert sign_gate("real", []) == 0
    assert sign_gate("fixture", ["unrate_change_12m"]) == 0
    assert "STOP" not in capsys.readouterr().out
