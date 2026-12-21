"""Validation of the two-stage model and the benchmark on the in-time holdout and the out-of-time period. Aggregates only.

  python -m crl.lgd.validate --profile real        -> data/lgd/results.json (gitignored; published by crl.lgd.lgd_publish)

Intervals are percentile 95% intervals from resamples of LOANS. A figure over fewer than 30 loans is not computed. A loss share is never
written here: with the group size it would give a count, and counts are published only through the suppressed cells of lgd_realised.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from crl import config, publish
from crl.lgd import model, realised
from crl.pd import psi, validate

MODELS = {"two_stage": ("p_loss", "severity", "el"), "benchmark": ("bench_p_loss", "bench_severity", "bench_el")}
SPLITS = ("dev_holdout", "oot")
DEV = ("dev_train", "dev_holdout")


def resamples(rows: pd.DataFrame, n_boot: int, seed: int):
    """Weight vectors: how often each row's loan was drawn."""
    loans, inverse = np.unique(rows["loan_idx"].to_numpy(), return_inverse=True)
    rng = np.random.default_rng(seed)
    for _ in range(n_boot):
        yield np.bincount(rng.integers(0, len(loans), len(loans)), minlength=len(loans))[inverse].astype("float64")


def interval(rows: pd.DataFrame, stat, n_boot: int, seed: int) -> dict:
    """`stat(rows, weights)` -> float. Point estimate and interval, or nothing when the group holds fewer than 30 loans."""
    loans = int(rows["loan_idx"].nunique())
    if loans < publish.MIN_CELL:
        return {"v": None, "ci": None, "loans": None}
    draws = [stat(rows, w) for w in resamples(rows, n_boot, seed)]
    lo, hi = np.nanpercentile(draws, [2.5, 97.5])
    return {"v": float(stat(rows, np.ones(len(rows)))), "ci": [float(lo), float(hi)], "loans": loans}


def mean_of(col: str, ead: bool = False):
    def stat(rows: pd.DataFrame, w: np.ndarray) -> float:
        weight = w * rows["ebal"].to_numpy("float64") if ead else w
        return float(np.average(rows[col].to_numpy("float64"), weights=weight))
    return stat


def bias_of(pred: str, ead: bool = False):
    """Mean predicted minus mean realised."""
    return lambda rows, w: mean_of(pred, ead)(rows, w) - mean_of("lgd", ead)(rows, w)


def error_of(pred: str, kind: str):
    def stat(rows: pd.DataFrame, w: np.ndarray) -> float:
        d = rows[pred].to_numpy("float64") - rows["lgd"].to_numpy("float64")
        return float(np.average(np.abs(d), weights=w) if kind == "mae" else np.sqrt(np.average(d * d, weights=w)))
    return stat


def rank_of(pred: str):
    def stat(rows: pd.DataFrame, w: np.ndarray) -> float:
        take = np.repeat(np.arange(len(rows)), w.astype("int64"))
        x = rows[pred].to_numpy("float64")[take]
        return float(spearmanr(x, rows["lgd"].to_numpy("float64")[take]).statistic) if np.ptp(x) > 0 else np.nan
    return stat


def level(rows: pd.DataFrame, pred: str, n_boot: int, seed: int) -> dict:
    """Mean predicted and realised LGD of a group, default-weighted and EAD-weighted, with the bias."""
    out = {}
    for tag, ead in (("dw", False), ("ead", True)):
        out[tag] = {"predicted": interval(rows, mean_of(pred, ead), n_boot, seed), "realised": interval(rows, mean_of("lgd", ead), n_boot, seed),
                    "bias": interval(rows, bias_of(pred, ead), n_boot, seed)}
    return out


def metrics(rows: pd.DataFrame, n_boot: int, seed: int) -> dict:
    losses = rows[rows["loss"] == 1]
    out = {}
    for name, (p_col, sev_col, el_col) in MODELS.items():
        stage1 = validate.discrimination(rows[p_col].to_numpy("float64"), rows["loss"].to_numpy(), rows["loan_idx"].to_numpy(), n_boot, seed)
        out[name] = {"auc": {"v": stage1["auc"], "ci": stage1["auc_ci"]},
                     "severity": {k: interval(losses, s, n_boot, seed) for k, s in
                                  (("spearman", rank_of(sev_col)), ("mae", error_of(sev_col, "mae")), ("rmse", error_of(sev_col, "rmse")))},
                     "combined": {"mae": interval(rows, error_of(el_col, "mae"), n_boot, seed), **level(rows, el_col, n_boot, seed)}}
    return out


def by_bucket(rows: pd.DataFrame, n_buckets: int, n_boot: int, seed: int) -> dict:
    """Mean predicted and realised per LTV bucket. If exactly one bucket is too small, the next smallest is blanked with it."""
    sizes = {b: int(rows.loc[rows["bucket"] == b, "loan_idx"].nunique()) for b in range(n_buckets)}
    small = [b for b, n in sizes.items() if 0 < n < publish.MIN_CELL]
    if len(small) == 1:
        small.append(min((b for b, n in sizes.items() if n >= publish.MIN_CELL), key=sizes.get))
    out = {}
    for b in range(n_buckets):
        part = rows[rows["bucket"] == b] if b not in small else rows.iloc[:0]
        out[str(b)] = {name: level(part, cols[2], n_boot, seed) for name, cols in MODELS.items()}
    return out


def deciles(rows: pd.DataFrame, pred: str) -> list[dict]:
    """Calibration table: mean predicted and realised LGD by decile of predicted LGD (ties kept together by rank order)."""
    group = pd.qcut(rows[pred].rank(method="first"), 10, labels=False)
    return [{"decile": int(g) + 1, "predicted": float(part[pred].mean()), "realised": float(part["lgd"].mean())}
            for g, part in rows.groupby(group) if part["loan_idx"].nunique() >= publish.MIN_CELL]


def drop_share(preds: pd.DataFrame, n_boot: int, seed: int) -> dict:
    """How much of the development-to-out-of-time fall in mean realised LGD the model predicts through its features."""
    rows = preds[preds["split"].isin([*DEV, "oot"])].reset_index(drop=True)
    is_oot = (rows["split"] == "oot").to_numpy()
    out = {}
    for name, cols in MODELS.items():
        for tag, ead in (("dw", False), ("ead", True)):
            def falls(r, w, col, ead=ead):
                return mean_of(col, ead)(r, np.where(is_oot, 0, w)) - mean_of(col, ead)(r, np.where(is_oot, w, 0))

            out[f"{name}.{tag}"] = {
                "realised_fall": interval(rows, lambda r, w, falls=falls: falls(r, w, "lgd"), n_boot, seed),
                "predicted_fall": interval(rows, lambda r, w, falls=falls, c=cols[2]: falls(r, w, c), n_boot, seed),
                "share": interval(rows, lambda r, w, falls=falls, c=cols[2]: falls(r, w, c) / falls(r, w, "lgd"), n_boot, seed)}
    return out


def decompose(down: pd.DataFrame, other: pd.DataFrame, col: str, ead: bool) -> dict:
    """LGD = q x S (q: share of weight with a loss, S: mean LGD of those). Change = (q_d - q_o) S_o + q_d (S_d - S_o).
    Only the two terms and S are returned: q is a share of counts and is published from the suppressed cells."""
    def parts(rows: pd.DataFrame) -> tuple[float, float]:
        w = rows["ebal"].to_numpy("float64") if ead else np.ones(len(rows))
        loss = rows["loss"].to_numpy() == 1
        return float(w[loss].sum() / w.sum()), float(np.average(rows.loc[loss, col], weights=w[loss]))

    (qd, sd), (qo, so) = parts(down), parts(other)
    return {"q_down": qd, "q_other": qo, "s_down": sd, "s_other": so, "lgd_down": qd * sd, "lgd_other": qo * so,
            "difference": qd * sd - qo * so, "from_cure": (qd - qo) * so, "from_severity": qd * (sd - so), "ratio": (qd * sd) / (qo * so)}


def downturn(preds: pd.DataFrame, years: list[int], n_boot: int, seed: int) -> dict:
    """Downturn years against every other default of the estimation sample. The EAD-weighted q is a share of dollars, not of loans."""
    rows = preds.reset_index(drop=True)
    down = rows["year"].isin(years).to_numpy()
    out = {"decomposition": {tag: decompose(rows[down], rows[~down], "lgd", ead) for tag, ead in (("dw", False), ("ead", True))}}
    for tag, ead in (("dw", False), ("ead", True)):
        def ratio(r, w, ead=ead):
            return mean_of("lgd", ead)(r, np.where(down, w, 0)) / mean_of("lgd", ead)(r, np.where(down, 0, w))
        out[f"ratio_{tag}"] = interval(rows, ratio, n_boot, seed)
    out["groups"] = {g: level(part, "el", n_boot, seed) for g, part in (("down", rows[down]), ("other", rows[~down]))}
    return out


def feature_psi(df: pd.DataFrame, preds: pd.DataFrame, candidates: list[str]) -> dict:
    dev, oot = df["split"].isin(DEV), df["split"] == "oot"
    out = {}
    for name in candidates:
        ref = df.loc[dev, name]
        out[name] = psi.psi_value(psi.reference_bins(ref), ref, df.loc[oot, name])
    out["predicted_lgd"] = psi.psi_value(psi.reference_bins(preds.loc[dev, "el"]), preds.loc[dev, "el"], preds.loc[oot, "el"])
    return out


def results(df: pd.DataFrame, preds: pd.DataFrame, params: dict) -> dict:
    p = params["lgd"]
    n_boot, seed = p["bootstrap_resamples"], p["seed"]
    n_buckets = len(p["ltv_bucket_edges"]) + 2
    parts = {s: preds[preds["split"] == s].reset_index(drop=True) for s in SPLITS}
    sample = preds[preds["split"].isin(["dev_train", *SPLITS])]
    return {"metrics": {s: metrics(r, n_boot, seed) for s, r in parts.items()},
            "by_bucket": {s: by_bucket(r, n_buckets, n_boot, seed) for s, r in parts.items()},
            "deciles": {s: {name: deciles(r, cols[2]) for name, cols in MODELS.items()} for s, r in parts.items()},
            "by_year": {str(int(y)): {"split": "oot" if (g["split"] == "oot").all() else "dev",
                                      **{name: level(g.reset_index(drop=True), cols[2], n_boot, seed) for name, cols in MODELS.items()}}
                        for y, g in sample.groupby("year")},
            "oot_fall": drop_share(sample, n_boot, seed),
            "downturn": downturn(sample, p["downturn_years"], n_boot, seed),
            "psi": feature_psi(df, preds, p["candidates"]),
            "n_boot": n_boot}


def main(profile: str) -> None:
    params = config.load_params(profile)
    preds_path = model.paths(profile)[1]
    preds = pd.read_parquet(preds_path)
    df = model.frame(realised.load(profile), params)
    if len(df) != len(preds) or not (df["loan_idx"].to_numpy() == preds["loan_idx"].to_numpy()).all():
        raise ValueError("predictions do not match the current sample: run crl.lgd.model again")
    out = results(df, preds, params)
    preds_path.with_name("results.json").write_text(json.dumps(out, indent=1, default=float))
    for s in SPLITS:
        print(f"{s}: validated")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
