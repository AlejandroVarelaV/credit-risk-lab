"""Phase 4, stop 1: staging rules, curve pooling and the scenario parser. Hand-built cases; no real data."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from crl import config
from crl.ecl import curves, scenarios, staging

P = config.load_params("fixture")["ecl"]
T = 2018 * 12 + 11


def frame(**cols) -> pd.DataFrame:
    base = {"status": "00", "n_open_episodes": 0, "t_idx": T, "last_cure_idx": np.nan, "first_dec_idx": T - 24, "pd_now": 0.01, "pd_first": 0.01}
    n = max(len(v) for v in cols.values())
    return pd.DataFrame({k: cols.get(k, [v] * n) for k, v in base.items()})


def test_stage1_is_the_default():
    out = staging.stage(frame(status=["00"]), P)
    assert out["stage"].tolist() == [1]


def test_stage3_beats_every_other_trigger():
    out = staging.stage(frame(status=["02"], n_open_episodes=[1], pd_now=[0.2]), P)
    assert out["stage"].tolist() == [3] and bool(out["dpd30"][0]) and bool(out["sicr"][0])


@pytest.mark.parametrize("status,expected", [("00", 1), ("01", 2), ("02", 2)])
def test_dpd30_is_status_01_or_02(status, expected):
    assert staging.stage(frame(status=[status]), P)["stage"].tolist() == [expected]


@pytest.mark.parametrize("now,first,expected", [
    (0.0500, 0.0200, True),     # ratio 2.5 and 3 points higher
    (0.0149, 0.0075, False),    # ratio 1.99
    (0.0040, 0.0010, False),    # ratio 4 but only 0.3 points higher
])
def test_sicr_needs_both_conditions(now, first, expected):
    assert staging.stage(frame(pd_now=[now], pd_first=[first]), P)["sicr"].tolist() == [expected]


def test_sicr_boundaries_are_inclusive():
    out = staging.stage(frame(pd_now=[0.010, 0.0499999], pd_first=[0.005, 0.025]), P)
    assert out["sicr"].tolist() == [True, False]        # exactly 2x and exactly +0.5 points; 1.99999x


def test_sicr_not_applicable_in_the_first_december():
    out = staging.stage(frame(first_dec_idx=[T], pd_now=[0.5], pd_first=[0.01]), P)
    assert out["sicr"].tolist() == [False] and out["sicr_applicable"].tolist() == [False] and out["stage"].tolist() == [1]


def test_probation_window():
    cures = [T, T - 12, T - 13, np.nan]
    out = staging.stage(frame(last_cure_idx=cures), P)
    assert out["probation"].tolist() == [True, True, False, False]


def test_trigger_set_letters_and_overlap():
    f = staging.stage(frame(status=["01", "00", "01", "00"], pd_now=[0.05, 0.05, 0.01, 0.01], pd_first=[0.01, 0.01, 0.01, 0.01],
                            last_cure_idx=[T - 1, np.nan, np.nan, np.nan]), P)
    assert staging.trigger_set(f).tolist() == ["DSP", "S", "D", "none"]


def test_two_open_episodes_fail_and_unknown_status_fails():
    with pytest.raises(ValueError, match="more than one open"):
        staging.stage(frame(n_open_episodes=[2]), P)
    with pytest.raises(ValueError, match="neither two digits nor RA"):
        staging.stage(frame(status=["XX"]), P)


def test_curve_pooling_closes_bands_from_the_oldest_age():
    assert curves.pool([500, 400, 300, 120, 30, 20, 10], 100) == [(0, 0), (1, 1), (2, 2), (3, 6)]
    assert curves.pool([10, 20, 30], 100) == [(0, 2)]
    assert curves.pool([50, 60, 70, 80], 100) == [(0, 1), (2, 3)]


def test_scenario_parser_reads_declared_tables(tmp_path):
    def table(heading, rows):
        body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
        return f'<h5 class="tablehead">{heading}</h5><table>{body}</table>'

    def rows(first, unemp, hpi, n):
        out = [["h"] * 14] * 3
        for i in range(n):
            q = i + {"2019Q1": 0, "2018Q4": 3}[first]
            year = (2018 if first == "2018Q4" else 2019) + q // 4
            out.append([f"Q{q % 4 + 1} {year}", *["1.0"] * 4, f"{unemp}", *["1.0"] * 7, "20,000", f"{hpi}", "300", "20.0"])
        return out

    page = "".join([table("Table 1.A. Historical", rows("2018Q4", 3.8, 205, 10)), table("Table 1.B. x", rows("2018Q4", 1, 1, 10)),
                    table("Table 2.A. baseline", rows("2019Q1", 3.7, 207, 13)), table("Table 2.B. x", rows("2019Q1", 1, 1, 13)),
                    table("Table 3.A. adverse", rows("2019Q1", 6.0, 190, 13)), table("Table 3.B. x", rows("2019Q1", 1, 1, 13)),
                    table("Table 4.A. severely", rows("2019Q1", 9.0, 160, 13)), table("Table 4.B. x", rows("2019Q1", 1, 1, 13))])
    df = scenarios.parse(page, config.load_params("fixture"))
    sev = df[df["scenario"] == "severely_adverse"]
    assert len(sev) == 13 and sev["unemployment"].iloc[0] == 9.0 and sev["hpi"].iloc[0] == 160.0 and sev["quarter"].iloc[0] == "2019Q1"
    with pytest.raises(ValueError):
        scenarios.parse(page.replace("Table 4.A.", "Table 9.A."), config.load_params("fixture"))
