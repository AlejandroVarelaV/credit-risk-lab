"""Discrimination (AUC, Gini, KS, bootstrap by loan), calibration by grade (binomial test, Jeffreys intervals), score PSI. Pure numpy/scipy."""
from __future__ import annotations

import numpy as np
from scipy import stats


def _auc_ks(inv: np.ndarray, n_u: int, y: np.ndarray, w: np.ndarray | None) -> tuple[float, float]:
    wy = y if w is None else w * y
    wn = (1 - y) if w is None else w * (1 - y)
    pos = np.bincount(inv, weights=wy, minlength=n_u)
    neg = np.bincount(inv, weights=wn, minlength=n_u)
    P, N = pos.sum(), neg.sum()
    if P == 0 or N == 0:
        return float("nan"), float("nan")      # a resample without defaults (tiny samples only)
    below = np.cumsum(neg) - neg
    auc = float((pos * (below + 0.5 * neg)).sum() / (P * N))          # ties count one half
    ks = float(np.max(np.abs(np.cumsum(pos) / P - np.cumsum(neg) / N)))
    return auc, ks


def discrimination(score: np.ndarray, y: np.ndarray, loan: np.ndarray, n_boot: int, seed: int) -> dict:
    """AUC, Gini and KS, with percentile 95% intervals from `n_boot` resamples of LOANS (all rows of a loan move together)."""
    y = y.astype("float64")
    u, inv = np.unique(score, return_inverse=True)
    lu, linv = np.unique(loan, return_inverse=True)
    auc, ks = _auc_ks(inv, len(u), y, None)
    rng = np.random.default_rng(seed)
    L = len(lu)
    draws = np.empty((n_boot, 2))
    for b in range(n_boot):
        counts = np.bincount(rng.integers(0, L, L), minlength=L)
        draws[b] = _auc_ks(inv, len(u), y, counts[linv].astype("float64"))
    lo, hi = np.nanpercentile(draws, [2.5, 97.5], axis=0)
    return {"auc": auc, "auc_ci": [float(lo[0]), float(hi[0])], "gini": 2 * auc - 1, "gini_ci": [float(2 * lo[0] - 1), float(2 * hi[0] - 1)],
            "ks": ks, "ks_ci": [float(lo[1]), float(hi[1])], "rows": int(len(y)), "loans": int(L), "defaults": int(y.sum()), "n_boot": n_boot}


def paired_gini_difference(score_a: np.ndarray, score_b: np.ndarray, y: np.ndarray, loan: np.ndarray, n_boot: int, seed: int) -> dict:
    """Gini of model B minus Gini of model A on the SAME rows, with a percentile 95% interval from paired resamples of loans: every resample
    draws the loans once and both models are scored on it (same seed as `discrimination`, so the resamples are the same ones)."""
    y = y.astype("float64")
    ua, ia = np.unique(score_a, return_inverse=True)
    ub, ib = np.unique(score_b, return_inverse=True)
    lu, linv = np.unique(loan, return_inverse=True)
    L = len(lu)
    diff = 2 * (_auc_ks(ib, len(ub), y, None)[0] - _auc_ks(ia, len(ua), y, None)[0])
    rng = np.random.default_rng(seed)
    draws = np.empty(n_boot)
    for b in range(n_boot):
        w = np.bincount(rng.integers(0, L, L), minlength=L)[linv].astype("float64")
        draws[b] = 2 * (_auc_ks(ib, len(ub), y, w)[0] - _auc_ks(ia, len(ua), y, w)[0])
    lo, hi = np.nanpercentile(draws, [2.5, 97.5])
    return {"difference": float(diff), "ci": [float(lo), float(hi)], "n_boot": n_boot, "share_positive": float(np.nanmean(draws > 0))}


def jeffreys(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    a = (1 - level) / 2
    lo = 0.0 if k == 0 else float(stats.beta.ppf(a, k + 0.5, n - k + 0.5))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - a, k + 0.5, n - k + 0.5))
    return lo, hi


def binomial_p(k: int, n: int, p: float) -> float:
    return float(stats.binomtest(int(k), int(n), float(p)).pvalue)


def distinct_by(group: np.ndarray, loan: np.ndarray, n_groups: int) -> np.ndarray:
    """Number of distinct loans in each group 0..n_groups-1."""
    key = np.unique(group.astype("int64") * (int(loan.max()) + 1) + loan.astype("int64"))
    return np.bincount(key // (int(loan.max()) + 1), minlength=n_groups)


def grade_table(grade: np.ndarray, y: np.ndarray, loan: np.ndarray, pred: list[float], pd_row: np.ndarray) -> list[dict]:
    k = len(pred)
    rows = np.bincount(grade, minlength=k)
    bad = np.bincount(grade, weights=y, minlength=k).astype(int)
    loans = distinct_by(grade, loan, k)
    out = []
    for j in range(k):
        n, d = int(rows[j]), int(bad[j])
        lo, hi = jeffreys(d, n) if n else (float("nan"), float("nan"))
        out.append({"grade": j + 1, "rows": n, "loans": int(loans[j]), "defaults": d, "predicted": pred[j], "observed": d / n if n else None,
                    "jeffreys": [lo, hi], "p_value": binomial_p(d, n, pred[j]) if n else None,
                    "mean_row_pd": float(pd_row[grade == j].mean()) if n else None})
    return out


def roc_bins(score: np.ndarray, y: np.ndarray, loan: np.ndarray, max_bins: int, min_defaults: int = 100) -> dict:
    """ROC at coarse thresholds: bins from the highest score down, each with about the same number of defaults (at least min_defaults),
    cut only between different score values. Returns per-bin counts (rows, loans, defaults) and the ROC points."""
    order = np.argsort(-score, kind="stable")
    s, yy, ll = score[order], y[order].astype("int64"), loan[order]
    P = int(yy.sum())
    k = max(1, min(max_bins, P // min_defaults))
    cum_def = np.cumsum(yy)
    targets = P * np.arange(1, k) / k
    cuts = []
    for t in targets:
        i = int(np.searchsorted(cum_def, t))
        while i + 1 < len(s) and s[i + 1] == s[i]:
            i += 1
        if (not cuts or i > cuts[-1]) and i < len(s) - 1:
            cuts.append(i)
    edges = [0] + [c + 1 for c in cuts] + [len(s)]
    g = np.zeros(len(s), dtype="int64")
    for b, (a, z) in enumerate(zip(edges[:-1], edges[1:], strict=True)):
        g[a:z] = b
    nb = len(edges) - 1
    rows = np.bincount(g, minlength=nb)
    dfl = np.bincount(g, weights=yy, minlength=nb).astype(int)
    loans_d = distinct_by(g[yy == 1], ll[yy == 1], nb) if (yy == 1).any() else np.zeros(nb, int)
    loans_n = distinct_by(g[yy == 0], ll[yy == 0], nb)
    N = int(len(s) - P)
    cd, cn = np.cumsum(dfl), np.cumsum(rows - dfl)
    return {"bins": [{"rows": int(rows[b]), "defaults": int(dfl[b]), "nondefaults": int(rows[b] - dfl[b]), "default_loans": int(loans_d[b]),
                      "nondefault_loans": int(loans_n[b]), "score_min": float(s[edges[b + 1] - 1])} for b in range(nb)],
            "roc": [[0.0, 0.0]] + [[float(cn[b] / N), float(cd[b] / P)] for b in range(nb)], "P": P, "N": N}
