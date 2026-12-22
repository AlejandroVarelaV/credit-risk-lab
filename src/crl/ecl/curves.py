"""Seasoning (annual default hazard by loan age) and prepayment (annual prepayment rate by loan age), estimated on the development rows.

Rows are the December snapshots of the Phase 2 extract (data/pd/pd_rows.parquet), splits dev_train and dev_holdout (observation 2005-12 to
2012-12). Loan age is whole years of months_since_first_payment. A row defaults if default_12m = 1 and prepays if its 12-month exit is a
prepayment (a default that starts first wins). Ages are pooled from the OLDEST down until every band holds at least `curve_min_defaults`
defaults; the last band's rate applies to every older age (the data hold no older loans in the development period).

  python -m crl.ecl.curves --profile real      -> data/ecl/curves.json (counts included; published through crl.ecl.ecl_stage1)
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import statsmodels.api as sm
from scipy.special import expit

from crl import config
from crl.ecl.portfolio import ecl_dir
from crl.pd.extract import out_path

DEV = "('dev_train', 'dev_holdout')"


def pool(defaults: list[int], minimum: int) -> list[tuple[int, int]]:
    """Index ranges (first, last), inclusive, over ages 0..n-1: from the oldest age down, a band closes once it holds `minimum` defaults.
    A younger remainder under the minimum joins the next older band."""
    n, bands, hi, acc = len(defaults), [], len(defaults) - 1, 0
    for i in range(n - 1, -1, -1):
        acc += defaults[i]
        if acc >= minimum:
            bands.append((i, hi))
            hi, acc = i - 1, 0
    if hi >= 0:
        if bands:
            bands[-1] = (0, bands[-1][1])
        else:
            bands.append((0, n - 1))
    return sorted(bands)


def year_adjusted(con, src: str, where: str, age: str, bands: list[tuple[int, int]]) -> dict:
    """Age hazard with observation-year fixed effects: logit P(default) = gamma_band + alpha_year (alpha of the first year = 0), fitted on the
    counts of (age band, observation year) cells, so the crisis years do not shape the age curve. The adjusted hazard of a band is the mean of
    expit(gamma_band + alpha_year) over the development rows (standardised to the same year mix for every band). `log_odds` are the gamma."""
    case = " ".join(f"when {age} between {lo} and {hi} then {i}" for i, (lo, hi) in enumerate(bands))
    cells = con.execute(f"select case {case} end as b, obs_year, count(*), sum(default_12m) from {src} where {where} group by 1, 2 order by 1, 2").fetchall()
    years = sorted({c[1] for c in cells})
    X = np.zeros((len(cells), len(bands) + len(years) - 1))
    n = np.array([c[2] for c in cells], float)
    d = np.array([c[3] for c in cells], float)
    for r, (b, y, _, _) in enumerate(cells):
        X[r, b] = 1
        if years.index(y) > 0:
            X[r, len(bands) + years.index(y) - 1] = 1
    res = sm.GLM(np.column_stack([d, n - d]), X, family=sm.families.Binomial()).fit()
    gamma = res.params[: len(bands)]
    alpha = np.concatenate([[0.0], res.params[len(bands):]])
    share = {y: float(sum(c[2] for c in cells if c[1] == y) / n.sum()) for y in years}
    adjusted = [float(sum(share[y] * expit(g + a) for y, a in zip(years, alpha, strict=True))) for g in gamma]
    return {"years": years, "log_odds": [float(g) for g in gamma], "year_effects": [float(a) for a in alpha], "adjusted_hazard": adjusted,
            "year_mix": share, "converged": bool(res.converged), "se_log_odds": [float(e) for e in res.bse[: len(bands)]]}


def main(profile: str) -> None:
    p = config.load_params(profile)
    minimum = p["ecl"]["curve_min_defaults"]
    con = config.connect(":memory:")
    src = f"read_parquet('{out_path(profile)}')"
    age = "greatest(months_since_first_payment, 0) // 12"
    where = f"split in {DEV} and months_since_first_payment is not null"
    rows = con.execute(f"select {age} as a, count(*), sum(default_12m), sum((exit_12m = 'prepaid')::integer) from {src} where {where} "
                       "group by 1 order by 1").fetchall()
    ages = [r[0] for r in rows]
    if ages != list(range(len(ages))):
        raise SystemExit("loan ages are not contiguous from 0")
    bands = pool([int(r[2]) for r in rows], minimum)
    out = []
    for lo, hi in bands:
        n, d, pre, loans = con.execute(
            f"select count(*), sum(default_12m), sum((exit_12m = 'prepaid')::integer), count(distinct loan_id) from {src} "
            f"where {where} and {age} between {lo} and {hi}").fetchone()
        out.append({"age_first": lo, "age_last": hi, "open_ended": hi == len(ages) - 1, "rows": int(n), "defaults": int(d),
                    "prepayments": int(pre), "loans": int(loans), "hazard": d / n, "prepay": pre / n})
    res = {"min_defaults": minimum, "max_age_observed": len(ages) - 1, "bands": out, "year_adjusted": year_adjusted(con, src, where, age, bands)}
    path = ecl_dir(profile) / "curves.json"
    path.write_text(json.dumps(res, indent=1))
    print(f"curves[{profile}]: ages 0..{len(ages) - 1}, {len(out)} bands -> {path.relative_to(config.ROOT)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
