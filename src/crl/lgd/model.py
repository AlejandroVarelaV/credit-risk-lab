"""Two-stage LGD model and the LTV benchmark, fitted on development training episodes only.

Stage 1: P(loss), logistic regression on WoE bins (the Phase 2 binning code; the event is "loss", so WoE = ln(no loss / loss) and the
expected coefficient is negative). Stage 2: E[LGD | LGD > 0], fractional logit on bins of the capped LGD (encoding = logit of the bin mean
minus logit of the overall mean; expected coefficient positive). Expected LGD = P(loss) x severity. No step looks at out-of-time rows and
nothing is recalibrated to them.

  python -m crl.lgd.model --profile real        -> data/lgd/model.json (bins, coefficients) and data/lgd/preds.parquet (gitignored)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.special import expit, logit
from statsmodels.stats.outliers_influence import variance_inflation_factor

from crl import config
from crl.lgd import realised, sample
from crl.pd import binning

CATEGORICAL = ["occupancy", "purpose", "property_type", "state", "foreclosure_regime"]
CLIP = 1e-4


def levels(params: dict) -> dict:
    """Declared levels of every nominal feature."""
    out = dict(params["lgd"]["categories"])
    out["state"] = [*params["macro"]["states"], *params["lgd"]["unclassified_territories"]]
    return out


def frame(rows: pd.DataFrame, params: dict) -> pd.DataFrame:
    """The estimation sample with the candidate features. An undeclared category fails: it never becomes "missing"."""
    df = rows[rows["category"].isin(sample.INCLUDED)].reset_index(drop=True)
    for col, allowed in levels(params).items():
        values = df[col].astype("object")
        bad = int((values.notna() & ~values.isin(allowed)).sum())
        if bad:
            raise ValueError(f"{col}: {bad} episodes hold a category that config/params.yml does not declare")
        df[col] = values.where(values.notna(), None)
    for col in params["lgd"]["candidates"]:
        if col not in CATEGORICAL:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    df["loss"] = (df["raw"] > 0).astype("int64")
    df["loan_idx"] = pd.factorize(df["loan_id"])[0].astype("int64")
    return df


# ---------------------------------------------------------------- binning
def fit_loss_bins(name: str, x: pd.Series, y: np.ndarray, direction: int, p: dict) -> dict:
    if name in p["discrete"]:
        return binning.fit_discrete(name, x, y, direction, p["discrete_min"], p["discrete_min"], p["max_bins"], p["missing_min"])
    return binning.fit_variable(name, x, y, direction, p["max_bins"], p["min_bin_share"], missing_min_defaults=p["missing_min"])


def fit_severity_bins(name: str, x: pd.Series, t: np.ndarray, direction: int, p: dict) -> dict:
    """Continuous-target bins (optbinning), recounted here; `woe` holds the encoding and `iv` the share of variance between bins."""
    from optbinning import ContinuousOptimalBinning

    kind = "categorical" if name in CATEGORICAL else "numeric"
    spec = {"var": name, "kind": kind, "monotone": direction, "missing_names": ["missing"]}
    if name in p["discrete"]:
        values = np.unique(x.dropna().to_numpy("float64"))
        spec["splits"] = [float(v) for v in (values[:-1] + values[1:]) / 2]
        spec["bins"] = [{} for _ in values]
    else:
        xv = x.to_numpy(dtype=object) if kind == "categorical" else x.to_numpy("float64")
        trend = {1: "ascending", -1: "descending", 0: "auto"}[direction] if kind == "numeric" else "auto"
        extra = {"monotonic_trend": trend} if kind == "numeric" else {}
        ob = ContinuousOptimalBinning(name=name, dtype="numerical" if kind == "numeric" else "categorical", max_n_bins=p["max_bins"],
                                      min_bin_size=p["min_bin_share"], **extra)
        ob.fit(xv, t)
        spec["status"] = ob.status
        if kind == "numeric":
            spec["splits"] = [float(s) for s in ob.splits]
            spec["bins"] = [{} for _ in range(len(spec["splits"]) + 1)]
        else:
            spec["bins"] = [{"cats": [str(c) for c in g]} for g in ob.splits]
    k = len(spec["bins"])
    idx = binning.raw_assign(spec, x)
    n = np.bincount(idx, minlength=k + 1).astype("float64")
    s = np.bincount(idx, weights=t, minlength=k + 1)
    overall = float(t.mean())
    mean = np.divide(s, n, out=np.full(k + 1, overall), where=n > 0)
    merged = None
    if n[k] < p["missing_min"]:
        merged = int(np.argmin(np.abs(mean[:k] - (mean[k] if n[k] else overall))))
        n[merged] += n[k]
        s[merged] += s[k]
        n[k] = 0
        mean = np.divide(s, n, out=np.full(k + 1, overall), where=n > 0)
    code = logit(np.clip(mean, CLIP, 1 - CLIP)) - logit(np.clip(overall, CLIP, 1 - CLIP))
    for i in range(k):
        spec["bins"][i].update(n=int(n[i]), mean=float(mean[i]), woe=float(code[i]))
    spec["missing"] = [{"name": "missing", "merged_into": merged, "n": int(n[k]), "woe": float(code[merged if merged is not None else k])}]
    spec["iv"] = float(np.sum(n * (mean - overall) ** 2) / (len(t) * t.var())) if t.var() else 0.0
    return spec


def add_unseen_levels(spec: dict, declared: list) -> None:
    """A declared category with no training row joins the bin closest to average (recorded); undeclared ones fail earlier."""
    seen = {c for b in spec["bins"] for c in b["cats"]}
    unseen = [c for c in declared if c not in seen]
    if unseen:
        target = min(range(len(spec["bins"])), key=lambda i: abs(spec["bins"][i]["woe"]))
        spec["bins"][target]["cats"] += unseen
        spec["unseen_in_training"] = unseen


# ---------------------------------------------------------------- fit and selection
def fit_glm(W: pd.DataFrame, y: np.ndarray, groups: np.ndarray, stage: str) -> dict:
    """Stage 1: logit. Stage 2: fractional logit. Standard errors clustered by loan in both."""
    X = sm.add_constant(W.astype("float64"), has_constant="add")
    kw = {"cov_type": "cluster", "cov_kwds": {"groups": groups}}
    model = sm.Logit(y, X) if stage == "loss" else sm.GLM(y, X, family=sm.families.Binomial())
    res = model.fit(disp=0, maxiter=100, **kw) if stage == "loss" else model.fit(maxiter=100, **kw)
    vif = {c: float(variance_inflation_factor(X.to_numpy(), i)) for i, c in enumerate(X.columns) if c != "const"}
    return {"coef": res.params.to_dict(), "se": res.bse.to_dict(), "p": res.pvalues.to_dict(), "z": res.tvalues.to_dict(), "vif": vif,
            "n": int(res.nobs)}


def select(W: pd.DataFrame, y: np.ndarray, groups: np.ndarray, stage: str, max_vars: int) -> tuple[dict, list[dict]]:
    sign = -1 if stage == "loss" else 1
    cols, log = list(W.columns), []
    while True:
        fit = fit_glm(W[cols], y, groups, stage)
        wrong = [c for c in cols if fit["coef"][c] * sign <= 0]
        if wrong:
            c = max(wrong, key=lambda c: abs(fit["z"][c]))
            log.append({"variable": c, "reason": "wrong sign", "coef": fit["coef"][c]})
        elif len(cols) > max_vars:
            c = min(cols, key=lambda c: abs(fit["coef"][c]) * float(W[c].std()))
            log.append({"variable": c, "reason": f"more than {max_vars} variables: smallest contribution", "coef": fit["coef"][c]})
        else:
            fit["variables"] = cols
            return fit, log
        cols.remove(c)


def fit_stage(train: pd.DataFrame, stage: str, params: dict) -> dict:
    p = params["lgd"]
    directions = p["monotone_loss" if stage == "loss" else "monotone_severity"]
    y = (train["loss"] if stage == "loss" else train["lgd"]).to_numpy("float64")
    specs, dropped = {}, []
    for name in p["candidates"]:
        fit = fit_loss_bins if stage == "loss" else fit_severity_bins
        spec = fit(name, train[name], y.astype("int64") if stage == "loss" else y, directions.get(name, 0), p)
        if name in CATEGORICAL:
            add_unseen_levels(spec, levels(params)[name])
        specs[name] = spec
        if len(spec["bins"]) < 2 and not any(m.get("merged_into") is None and m.get("n") for m in spec["missing"]):
            why = "no split in the required direction: the observed relation is flat or runs the other way" if directions.get(name) else "a single bin"
            dropped.append({"variable": name, "reason": why})
        elif stage == "loss" and spec["iv"] < p["iv_drop_below"]:
            dropped.append({"variable": name, "reason": f"information value {spec['iv']:.3f} below {p['iv_drop_below']}"})
    names = [n for n in specs if n not in {d["variable"] for d in dropped}]
    W = binning.woe_matrix({n: specs[n] for n in names}, train)
    W = W.astype("float64")
    kept, pairs = binning.correlation_screen(specs, W, p["corr_max"])
    for n in names:
        if n not in kept:
            other = next(x for x in pairs if n in (x["a"], x["b"]))
            dropped.append({"variable": n, "reason": f"correlation {other['corr']:.2f} with {other['a'] if other['b'] == n else other['b']}"})
    result, log = select(W[kept], y, train["loan_idx"].to_numpy(), stage, p["max_model_vars"])
    return {"specs": specs, "fit": result, "dropped": dropped + log,
            "iv": {n: specs[n]["iv"] for n in specs}, "n_train": int(len(train))}


def score(stage: dict, df: pd.DataFrame) -> np.ndarray:
    fit = stage["fit"]
    W = binning.woe_matrix({n: stage["specs"][n] for n in fit["variables"]}, df)
    z = np.full(len(df), fit["coef"]["const"])
    for n in fit["variables"]:
        z += fit["coef"][n] * W[n].to_numpy("float64")
    return expit(z)


def benchmark(train: pd.DataFrame, edges: list, min_group: int = 30) -> list[dict]:
    """Mean realised LGD, loss share and severity by updated LTV bucket (last: missing). A bucket under 30 loans takes the overall figures."""
    def summary(rows: pd.DataFrame) -> dict:
        losses = rows[rows["loss"] == 1]
        return {"mean": float(rows["lgd"].mean()), "p_loss": float(rows["loss"].mean()), "severity": float(losses["lgd"].mean())}

    bucket = realised.ltv_bucket(train["updated_ltv"], edges)
    out = []
    for b in range(len(edges) + 2):
        rows = train[bucket == b]
        out.append(summary(rows) if rows["loan_id"].nunique() >= min_group else summary(train) | {"overall": True})
    return out


def fit_all(df: pd.DataFrame, params: dict) -> tuple[dict, pd.DataFrame]:
    train = df[df["split"] == "dev_train"].reset_index(drop=True)
    loss = fit_stage(train, "loss", params)
    severity = fit_stage(train[train["loss"] == 1].reset_index(drop=True), "severity", params)
    edges = params["lgd"]["ltv_bucket_edges"]
    bench = benchmark(train, edges)
    out = df[["loan_idx", "split", "year", "category", "lgd", "loss", "ebal"]].copy()
    out["bucket"] = realised.ltv_bucket(df["updated_ltv"], edges)
    out["p_loss"] = score(loss, df)
    out["severity"] = score(severity, df)
    out["el"] = out["p_loss"] * out["severity"]
    for col, key in (("bench_p_loss", "p_loss"), ("bench_severity", "severity"), ("bench_el", "mean")):
        out[col] = [bench[b][key] for b in out["bucket"]]
    return {"loss": loss, "severity": severity, "benchmark": bench}, out


def paths(profile: str, root: Path | None = None) -> tuple[Path, Path]:
    base = config.paths(profile, root)["base"] / "lgd"
    return base / "model.json", base / "preds.parquet"


def main(profile: str) -> None:
    params = config.load_params(profile)
    model, preds = fit_all(frame(realised.load(profile), params), params)
    model_path, preds_path = paths(profile)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_text(json.dumps(model, indent=1, default=float))
    preds.to_parquet(preds_path, index=False)
    for stage in ("loss", "severity"):
        print(f"{stage}: {len(model[stage]['fit']['variables'])} variables, {len(model[stage]['dropped'])} dropped, n={model[stage]['n_train']:,}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
