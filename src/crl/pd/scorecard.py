"""WoE logistic scorecard: fit, sign and p-value checks, calibration to the long-run rate, points, rating scale."""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.optimize import brentq
from scipy.special import expit
from statsmodels.stats.outliers_influence import variance_inflation_factor

from crl.pd import binning


def fit_logit(W: pd.DataFrame, y: np.ndarray) -> dict:
    X = sm.add_constant(W.astype("float64"), has_constant="add")
    res = sm.Logit(y, X).fit(disp=0, maxiter=100)
    vif = {c: float(variance_inflation_factor(X.to_numpy(), i)) for i, c in enumerate(X.columns) if c != "const"}
    return {"coef": res.params.to_dict(), "se": res.bse.to_dict(), "p": res.pvalues.to_dict(), "z": res.tvalues.to_dict(), "vif": vif,
            "llf": float(res.llf), "n": int(res.nobs)}


def select_variables(W: pd.DataFrame, y: np.ndarray, p: dict) -> tuple[dict, list[dict]]:
    """The declared selection rule. Returns the final fit and the log of every dropped variable with the reason."""
    cols, log = list(W.columns), []
    while True:
        fit = fit_logit(W[cols], y)
        wrong = [c for c in cols if fit["coef"][c] >= 0]            # WoE = ln(good/bad): the coefficient must be negative
        if wrong:
            c = max(wrong, key=lambda c: abs(fit["z"][c]))
            log.append({"variable": c, "reason": "wrong sign", "coef": fit["coef"][c], "z": fit["z"][c]})
            cols.remove(c)
            continue
        if len(cols) > p["max_model_vars"]:
            contrib = {c: abs(fit["coef"][c]) * float(W[c].std()) for c in cols}
            c = min(contrib, key=contrib.get)
            log.append({"variable": c, "reason": f"more than {p['max_model_vars']} variables: smallest contribution", "contribution": contrib[c]})
            cols.remove(c)
            continue
        fit["variables"] = cols
        return fit, log


def sign_path(W: pd.DataFrame, y: np.ndarray, variable: str, others: list[str]) -> dict:
    """Why a variable has the wrong sign: its coefficient alone, and with each model variable added one at a time (positive = wrong sign)."""
    alone = fit_logit(W[[variable]], y)
    with_one = {o: fit_logit(W[[variable, o]], y)["coef"][variable] for o in others}
    return {"alone": alone["coef"][variable], "alone_z": alone["z"][variable], "with_one": with_one,
            "wrong_sign_with": [o for o, c in with_one.items() if c >= 0]}


def raw_logit(fit: dict, W: pd.DataFrame) -> np.ndarray:
    z = np.full(len(W), fit["coef"]["const"], dtype="float64")
    for c in fit["variables"]:
        z += fit["coef"][c] * W[c].to_numpy("float64")
    return z


def year_weights(years: np.ndarray) -> np.ndarray:
    """Weights so that every observation year counts equally: weighted mean of a row quantity = mean of the annual means."""
    u, inv, cnt = np.unique(years, return_inverse=True, return_counts=True)
    return 1.0 / (len(u) * cnt[inv])


def long_run_rate(years: np.ndarray, y: np.ndarray) -> float:
    return float(np.sum(year_weights(years) * y))


def solve_shift(z: np.ndarray, years: np.ndarray, target: float) -> float:
    w = year_weights(years)
    return float(brentq(lambda d: np.sum(w * expit(z + d)) - target, -10, 10, xtol=1e-12))


def points_table(fit: dict, specs: dict, p: dict, shift: float) -> tuple[list[dict], dict]:
    """Points per bin: -(beta * WoE + alpha / n) * Factor + Offset / n, alpha = calibrated intercept."""
    n = len(fit["variables"])
    factor = p["pdo"] / np.log(2)
    offset = p["base_points"] - factor * np.log(p["base_odds"])
    alpha = fit["coef"]["const"] + shift
    rows = []
    for v in fit["variables"]:
        beta, s = fit["coef"][v], specs[v]
        for i, b in enumerate(s["bins"]):
            rows.append({"variable": v, "bin": binning.label(s, i), "index": i, "woe": b["woe"], "n": b["n"], "bad": b["bad"],
                         "points": float(-(beta * b["woe"] + alpha / n) * factor + offset / n)})
        for g, m in enumerate(s["missing"]):
            if m["merged_into"] is None and m["n"]:
                rows.append({"variable": v, "bin": f"({m['name']})", "index": len(s["bins"]) + g, "woe": m["woe"], "n": m["n"], "bad": m["bad"],
                             "points": float(-(beta * m["woe"] + alpha / n) * factor + offset / n)})
    return rows, {"factor": float(factor), "offset": float(offset), "alpha": float(alpha), "n_vars": n}


def score_points(fit: dict, specs: dict, W: pd.DataFrame, shift: float, p: dict) -> np.ndarray:
    factor = p["pdo"] / np.log(2)
    offset = p["base_points"] - factor * np.log(p["base_odds"])
    z = raw_logit(fit, W) + shift
    return offset - factor * z      # equals the sum of the points over the bins of a loan (see tests)


def grade_edges(p: dict) -> np.ndarray:
    k = p["grade_boundaries"]
    return np.array([p["grade_pd_min"] * (p["grade_pd_max"] / p["grade_pd_min"]) ** (i / (k - 1)) for i in range(k)])


def build_scale(pd_dev: np.ndarray, years: np.ndarray, p: dict) -> dict:
    """Fixed edges, then the declared merge rule for grades with under min_grade_share of the development rows."""
    edges = list(grade_edges(p))
    merges = []
    while True:
        g = np.searchsorted(edges, pd_dev, side="right")
        share = np.bincount(g, minlength=len(edges) + 1) / len(pd_dev)
        small = [i for i in range(len(share)) if share[i] < p["min_grade_share"]]
        if not small or len(edges) == 0:
            break
        i = min(small, key=lambda j: share[j])
        pds = grade_pds(pd_dev, years, edges)
        cand = [j for j in (i - 1, i + 1) if 0 <= j < len(share)]
        j = min(cand, key=lambda j: abs(np.log(pds[j]) - np.log(pds[i])) if np.isfinite(pds[j]) and np.isfinite(pds[i]) else np.inf)
        drop = min(i, j)             # the boundary between grades i and j
        merges.append({"merged_grade": i + 1, "into_grade": j + 1, "share": float(share[i]), "boundary": float(edges[drop])})
        del edges[drop]
    return {"edges": [float(e) for e in edges], "merges": merges}


def grade_of(pd_values: np.ndarray, edges: list[float]) -> np.ndarray:
    return np.searchsorted(np.asarray(edges), pd_values, side="right")


def grade_pds(pd_dev: np.ndarray, years: np.ndarray, edges: list[float]) -> list[float]:
    """Long-run PD of each grade: the mean over observation years of the annual mean predicted PD of the grade."""
    g = grade_of(pd_dev, edges)
    out = []
    for j in range(len(edges) + 1):
        m = g == j
        ys = np.unique(years[m])
        out.append(float(np.mean([pd_dev[m & (years == y)].mean() for y in ys])) if len(ys) else float("nan"))
    return out
