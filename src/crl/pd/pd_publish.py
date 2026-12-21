"""Aggregated publications of Phase 2 through crl.publish: reports/json/pd_*.json. Every count is a named cell with its distinct-loan count;
metrics are derived floats; titles and alt text are generated here from the results. Nothing is loan-level and no figure shows a hidden cell.

Beeswarm note: a beeswarm draws one point per loan, which the licence rule forbids; the SHAP figure therefore shows the same information
aggregated: one point per quantile bin of a feature, at the bin's mean SHAP value."""
from __future__ import annotations

import argparse
import json
import math

import numpy as np

from crl import config, publish
from crl.figure_data import Cells
from crl.pd import binning
from crl.pd.extract import out_path
from crl.pd.scorecard_run import load_work, models_dir

LABEL = {"scorecard": "Scorecard", "xgb": "XGBoost"}
SAMPLE_LABEL = {"in_time": "in time", "oot_all": "out of time", "oot_ex_disaster": "out of time, without disaster defaults"}
SOURCE = "Source: Freddie Mac Single-Family Loan-Level Dataset, sample files."
VAR_LABEL = {"worst_status_12m": "Worst delinquency in 12 months", "fico": "FICO score", "updated_ltv": "Updated LTV", "dti": "Debt-to-income",
              "months_since_first_payment": "Months since first payment", "orig_term": "Original term", "channel": "Channel", "state": "State group",
              "n_borrowers": "Borrowers", "orig_spread": "Origination spread", "purpose": "Purpose", "current_balance": "Current balance",
              "n_30plus_12m": "Delinquencies in 12 months", "current_status": "Current status", "ltv": "LTV", "cltv": "CLTV",
              "mi_pct": "Mortgage insurance", "previously_defaulted": "Previously defaulted", "modified_flag": "Modified", "units": "Units",
              "occupancy": "Occupancy", "property_type": "Property type"}


PERCENT_VARS = {"updated_ltv", "ltv", "cltv", "dti", "mi_pct"}
WHOLE_VARS = {"fico", "months_since_first_payment", "orig_term", "n_borrowers"}
UNIT_LABEL = {"updated_ltv": "Updated LTV (%)", "dti": "Debt-to-income (%)", "ltv": "LTV (%)", "cltv": "CLTV (%)", "mi_pct": "Mortgage insurance (%)",
              "orig_spread": "Origination spread (percentage points)", "months_since_first_payment": "Months since first payment (months)",
              "orig_term": "Original term (months)", "current_balance": "Current balance ($)", "worst_status_12m": "Worst delinquency in 12 months (payments behind)"}  # noqa: E501
CHANNEL_NAME = {"third party": "Third party (broker, correspondent or unspecified)", "R": "Retail", "B": "Broker", "C": "Correspondent", "T": "Third party, not specified"}  # noqa: E501


def readable(var: str, spec: dict, i: int, members_by_size: dict[int, list[str]] | None = None) -> tuple[str, list[str] | None]:
    """A group label for people outside the project, and for nominal variables the full member list (largest first)."""
    if i >= len(spec["bins"]):
        return spec["missing"][i - len(spec["bins"])]["name"], None
    if spec["kind"] == "categorical":
        mem = members_by_size[i]
        if var == "channel":
            return " and ".join(CHANNEL_NAME.get(m, m) for m in mem), None
        shown = ", ".join(mem) if len(mem) <= 4 else f"{', '.join(mem[:3])} and {len(mem) - 3} more"
        return f"Group {i + 1}: {shown}", mem
    if "categories" in spec:
        c = spec["categories"][i]
        if len(c) == 1:
            return f"{c[0]:g}", None
        return (f"{min(c):g} or more" if max(c) >= 99 else f"{min(c):g} to {max(c):g}"), None
    sp = spec["splits"]
    lo = None if i == 0 else sp[i - 1]
    hi = None if i == len(sp) else sp[i]
    if var in PERCENT_VARS:
        f = lambda x: f"{x:.1f}"  # noqa: E731
        return (f"under {f(hi)}%" if lo is None else f"{f(lo)}% or more" if hi is None else f"{f(lo)}-{f(hi)}%"), None
    if var in WHOLE_VARS:                       # the splits sit between two whole numbers: x.5
        lo_i = None if lo is None else math.ceil(lo)
        hi_i = None if hi is None else math.ceil(hi) - 1
        return (f"under {hi_i + 1}" if lo_i is None else f"{lo_i} or more" if hi_i is None else f"{lo_i}-{hi_i}"), None
    if var == "current_balance":
        f = lambda x: f"${x / 1000:,.0f}k"  # noqa: E731
        return (f"under {f(hi)}" if lo is None else f"{f(lo)} or more" if hi is None else f"{f(lo)} to {f(hi)}"), None
    f = lambda x: f"{x:.2f}"  # noqa: E731
    return (f"under {f(hi)}" if lo is None else f"{f(lo)} or more" if hi is None else f"{f(lo)} to {f(hi)}"), None


def category_members(profile: str, var: str, spec: dict) -> dict[int, list[str]]:
    """Members of each group of a nominal variable, largest first (row counts of the development training rows; only counts are used)."""
    con = config.connect(":memory:")
    counts = dict(con.execute(f"select {var}, count(*) from read_parquet('{out_path(profile)}') where split = 'dev_train' group by 1").fetchall())
    return {i: sorted(b["cats"], key=lambda c: (-counts.get(c, 0), c)) for i, b in enumerate(spec["bins"])}


def label(v: str) -> str:
    return UNIT_LABEL.get(v) or VAR_LABEL.get(v, v)


def _finish(pub: dict, title: str, alt: str, subtitle: str, note: str) -> dict:
    pub.update(title=title, alt=alt, subtitle=subtitle, note=note)
    return pub


def roc_pub(res: dict) -> dict:
    c = Cells()
    series = []
    for mdl in ("scorecard", "xgb"):
        for smp in ("in_time", "oot_all"):
            r = res["roc"][mdl][smp]
            per = 8 if smp == "in_time" else 5
            pre = f"roc.{mdl}.{smp}"
            ids = []
            for b, x in enumerate(r["bins"]):
                d = c.add(f"{pre}.{b}.d", x["defaults"], x["default_loans"], per)
                n = c.add(f"{pre}.{b}.n", x["nondefaults"], x["nondefault_loans"], per)
                ids.append([d, n])
            td = c.add(f"{pre}.D", sum(x["defaults"] for x in r["bins"]), None, per)
            tn = c.add(f"{pre}.N", sum(x["nondefaults"] for x in r["bins"]), None, per)
            c.relations += [[td, [i[0] for i in ids]], [tn, [i[1] for i in ids]]]
            series.append({"model": mdl, "sample": smp, "bins": ids, "total_d": td, "total_n": tn, "auc": res["metrics"][mdl][smp]["auc"],
                           "gini": res["metrics"][mdl][smp]["gini"]})
    pub = c.publication("roc", {"series": series})
    a = {(s["model"], s["sample"]): s["auc"] for s in series}
    title = (f"The scorecard ranks out-of-time loans with AUC {a[('scorecard', 'oot_all')]:.3f}, against {a[('scorecard', 'in_time')]:.3f} in time; "
             f"XGBoost {a[('xgb', 'oot_all')]:.3f} against {a[('xgb', 'in_time')]:.3f}")
    alt = ("ROC curves for the scorecard and XGBoost, in-time holdout and out-of-time sample. " + title + ". Points are drawn at score bins with about equal numbers of defaults.")  # noqa: E501
    return _finish(pub, title, alt, "Share of defaults caught against share of non-defaults flagged, by score threshold",
                   f"Out of time: observation dates 2014-12 to 2018-12. In time: a 20% holdout of development loans. {SOURCE}")


def points_pub(profile: str, sc: dict, specs: dict) -> dict:
    rows = sc["points"]
    byv: dict[str, list] = {}
    for r in rows:
        byv.setdefault(r["variable"], []).append(r)
    spread = {v: max(r["points"] for r in rs) - min(r["points"] for r in rs) for v, rs in byv.items()}
    top = sorted(spread, key=lambda v: -spread[v])[:5]
    w = load_work(profile, "dev_train")
    cols = [str(c) for c in w["w_cols"]]
    c = Cells()
    out = []
    for v in top:
        col = w["W"][:, cols.index(v)]
        mem = category_members(profile, v, specs[v]) if specs[v]["kind"] == "categorical" else None
        bins = []
        for r in sorted(byv[v], key=lambda r: r["index"]):
            m = np.isclose(col, np.float32(r["woe"]), rtol=0, atol=1e-6)
            loans = len(np.unique(w["loan"][m]))
            n = c.add(f"p.{v}.{r['index']}.n", int(m.sum()), loans, 8)
            d = c.add(f"p.{v}.{r['index']}.d", int(w["y"][m].sum()), len(np.unique(w["loan"][m & (w["y"] == 1)])), 8)
            text, members = readable(v, specs[v], r["index"], mem)
            bins.append({"bin": text, "members": members, "points": r["points"], "rows": n, "defaults": d})
        tot = c.add(f"p.{v}.total", sum(c.values[b["rows"]] for b in bins), None, 8)
        c.relations.append([tot, [b["rows"] for b in bins]])
        out.append({"variable": v, "label": label(v), "bins": bins, "range": spread[v]})
    pub = c.publication("points", {"variables": out, "scale": sc["points_params"], "all_variables": [{"variable": v, "range": spread[v]} for v in sorted(spread, key=lambda v: -spread[v])]})  # noqa: E501
    best = out[0]
    title = f"{best['label']} moves the score most: {best['range']:.0f} points between its best and worst group"
    alt = ("Bar charts of scorecard points by group for the five variables with the widest point range: " + ", ".join(f"{o['label']} ({o['range']:.0f} points)" for o in out)  # noqa: E501
           + ". More points mean lower default risk. Groups with fewer than 30 loans are not shown.")
    return _finish(pub, title, alt, "Scorecard points by group, five variables with the widest range (more points = lower risk)",
                   f"600 points = odds of 50:1 (good:bad); every 20 points double the odds. Groups of fewer than {publish.MIN_CELL} loans or defaults are not drawn. {SOURCE}")  # noqa: E501


def calibration_pub(res: dict, sc: dict) -> dict:
    c = Cells()
    series = []
    for smp, per in (("development", 8), ("oot_all", 5)):
        tbl = res["calibration"]["scorecard"][smp]
        gs = []
        for t in tbl:
            pre = f"cal.{smp}.{t['grade']}"
            n = c.add(f"{pre}.n", t["rows"], t["loans"], per)
            d = c.add(f"{pre}.d", t["defaults"], None, per)
            gs.append({"grade": t["grade"], "rows": n, "defaults": d, "predicted": t["predicted"], "p_value": t["p_value"]})
        series.append({"sample": smp, "grades": gs})
    pub = c.publication("calibration", {"series": series, "edges": res["params"]["edges"]})
    oot = res["calibration"]["scorecard"]["oot_all"]
    below = sum(1 for t in oot if t["observed"] is not None and t["observed"] < t["predicted"])
    tot_pred = res["by_year"]["scorecard"]
    overall_o = sum(v["defaults"] for k, v in tot_pred.items() if int(k) >= 2014) / sum(v["rows"] for k, v in tot_pred.items() if int(k) >= 2014)
    overall_p = sum(v["pd_sum"] for k, v in tot_pred.items() if int(k) >= 2014) / sum(v["rows"] for k, v in tot_pred.items() if int(k) >= 2014)
    title = (f"Out of time, observed default rates are below the grade PDs in {below} of {len(oot)} grades; overall {100 * overall_o:.2f}% observed "
             f"against {100 * overall_p:.2f}% predicted")
    alt = ("Predicted PD and observed default rate by rating grade with 95% Jeffreys intervals, for development and out-of-time data, log scale. " + title + ".")  # noqa: E501
    return _finish(pub, title, alt, "Predicted PD (long-run) and observed default rate by grade, with 95% Jeffreys intervals",
                   f"The grade PD is the calibrated long-run PD; the out-of-time period is calmer, so over-prediction is expected. {SOURCE}")


def shap_pub(profile: str, xg: dict, n_bins: int = 8) -> dict:
    z = np.load(models_dir(profile) / "shap_sample.npz")
    vals, X, cols = z["values"], z["X"], [str(x) for x in z["cols"]]
    w = load_work(profile, "dev_train")
    pick = np.sort(np.random.default_rng(config.load_params(profile)["pd"]["xgb"]["seed"]).choice(len(w["y"]), len(X), replace=False))
    loan = w["loan"][pick]
    mean_abs = np.abs(vals).mean(axis=0)
    order = np.argsort(-mean_abs)
    c = Cells()
    feats = []
    for i in order[:10]:
        x = X[:, i]
        finite = ~np.isnan(x)
        u = np.unique(x[finite])
        if len(u) <= 12:      # counts, flags, codes: one group per value
            edges = (u[:-1] + u[1:]) / 2
        else:
            edges = np.unique(np.quantile(x[finite], np.linspace(0, 1, n_bins + 1)[1:-1])) if finite.any() else np.array([])
        b = np.where(finite, np.searchsorted(edges, x, side="right"), len(edges) + 1)
        bins = []
        for k in range(len(edges) + 2):
            m = b == k
            if not m.any():
                continue
            cid = c.add(f"shap.{cols[i]}.{k}", int(m.sum()), len(np.unique(loan[m])), 8)
            bins.append({"rows": cid, "mean_shap": float(vals[m, i].mean()), "mean_value": float(np.nanmean(x[m])) if (~np.isnan(x[m])).any() else None,
                         "q": k / max(len(edges), 1) if k <= len(edges) else None, "missing": k == len(edges) + 1})
        tot = c.add(f"shap.{cols[i]}.total", int(len(x)), None, 8)
        c.relations.append([tot, [bn["rows"] for bn in bins]])
        feats.append({"variable": cols[i], "label": label(cols[i]), "mean_abs": float(mean_abs[i]), "bins": bins})
    pub = c.publication("shap", {"features": feats, "dependence": [f["variable"] for f in feats[:3]], "rows": int(len(X))})
    top3 = ", ".join(f["label"] for f in feats[:3])
    title = f"XGBoost relies most on {top3}"
    alt = (f"SHAP summary for the XGBoost model on {len(X):,} development rows, aggregated to quantile bins of each feature, and dependence plots for "
           f"{top3}. Higher SHAP values raise predicted default risk.")
    return _finish(pub, title, alt, "Mean SHAP value (log-odds of default) by group of the feature, ten features with the largest mean |SHAP|",
                   f"Each point is a quantile group of a feature (at least {publish.MIN_CELL} loans), not a loan. Seeded sample of development rows. {SOURCE}")


def psi_pub(res: dict, features: list[str]) -> dict:
    fp = res["feature_psi"]
    years = sorted(res["samples_by_year"], key=lambda k: (k.split(":")[1], k))   # dev_train years, then oot years (2013 is never used)
    c = Cells()
    ycells = {}
    for k in years:
        split, yv = k.split(":")
        ycells[k] = c.add(f"psi.{split}.{yv}.rows", res["samples_by_year"][k]["rows"], res["samples_by_year"][k]["loans"], 8)
    matrix = {f: [fp[f][k] for k in years] for f in features}
    pub = c.publication("psi", {"features": features, "years": [k.split(":")[1] for k in years], "year_rows": [ycells[k] for k in years], "psi": matrix,
                                "bands": [0.1, 0.25], "n_development_years": sum(k.startswith("dev") for k in years), "scores": {m: res["psi"][m]["score_oot"] for m in ("scorecard", "xgb")}})  # noqa: E501
    peak = max(((fp[f][k], f, k) for f in features for k in years if k.startswith("oot")), default=None)
    large = sorted({f for f in features for k in years if k.startswith("oot") and fp[f][k] > 0.25})
    title = (f"{len(large)} of {len(features)} inputs drifted by more than 0.25 PSI out of time; the largest shift is {label(peak[1])} in {peak[2].split(':')[1]} "  # noqa: E501
             f"(PSI {peak[0]:.2f})") if peak else "Feature stability"
    alt = ("Heat map of the population stability index of each model input by observation year against the development training set. " + title + ". Bands: below 0.1 stable, 0.1 to 0.25 moderate, above 0.25 large.")  # noqa: E501
    return _finish(pub, title, alt, "Population stability index by input and observation year (reference: development training set)",
                   f"Years left of the line are development years (the reference is their pooled training rows); the rest are out of time. Early development years differ in "  # noqa: E501
                   f"seasoning by construction: the sample starts with the 2005 vintage, so loans observed in the first years are young, and seasoning inputs (months "  # noqa: E501
                   f"since first payment, balance) drift there without any change in behaviour. Deciles of the reference; missing values form their own group. {SOURCE}")  # noqa: E501


def results_pub(res: dict, sc: dict, xg: dict, specs: dict, discrete_vars: list[str]) -> dict:
    c = Cells()
    for smp, s in res["samples"].items():
        c.add(f"s.{smp}.rows", s["rows"], s["loans"], 8)
        c.add(f"s.{smp}.defaults", s["defaults"], None, 8)
    for mdl in ("scorecard", "xgb"):
        for smp in ("development", "in_time", "oot_all", "oot_ex_disaster"):
            for t in res["calibration"][mdl][smp]:
                pre = f"g.{mdl}.{smp}.{t['grade']}"
                c.add(f"{pre}.rows", t["rows"], t["loans"], 8)
                c.add(f"{pre}.defaults", t["defaults"], None, 8)
    for sp, d in res["splits"].items():
        c.add(f"split.{sp}.rows", d["rows"], d["loans"], 8)
        c.add(f"split.{sp}.loans", d["loans"], None, 1)
        c.add(f"split.{sp}.defaults", d["defaults"], None, 8)
        c.add(f"split.{sp}.disaster", d["disaster_defaults"], None, 8)
    discrete = []
    for v in [d for d in discrete_vars if d in specs]:
        bins = []
        for i, b in enumerate(specs[v]["bins"]):
            bins.append({"bin": binning.label(specs[v], i), "rows": c.add(f"dv.{v}.{i}.n", b["n"], None, 8), "defaults": c.add(f"dv.{v}.{i}.d", b["bad"], None, 8)})  # noqa: E501
        discrete.append({"variable": v, "bins": bins})
    dropped_detail = []          # univariate default rate of every variable dropped for a wrong sign (bins over all development training rows)
    for dd in sc["dropped_in_selection"]:
        v = dd["variable"]
        if dd["reason"] == "wrong sign" and v in specs:
            dropped_detail.append({"variable": v, "bins": [{"bin": binning.label(specs[v], i), "rows": c.add(f"dd.{v}.{i}.n", b["n"], None, 8),
                                                            "defaults": c.add(f"dd.{v}.{i}.d", b["bad"], None, 8)} for i, b in enumerate(specs[v]["bins"])]})
    extrap = {}
    for v, byyear in res.get("feature_range", {}).items():
        extrap[v] = {"top_edge": next(iter(byyear.values()))["top_edge"] if byyear else None, "years": {}}
        for k, t in byyear.items():
            extrap[v]["years"][k] = {"rows": c.add(f"xr.{v}.{k}.n", t["rows"], None, 8), "top_bin": c.add(f"xr.{v}.{k}.t", t["top_bin_rows"], None, 8),
                                     "beyond": c.add(f"xr.{v}.{k}.b", t["beyond_dev_max_rows"], None, 8)}
    mix = res.get("channel_mix")
    channel_mix = None
    if mix:
        chans = sorted({ch for part in ("by_year", "by_vintage") for d in mix[part].values() for ch in d})

        def block(part: str, tag: str) -> list[dict]:
            rows = []
            for key in sorted(mix[part]):
                d = mix[part][key]
                cells = {ch: c.add(f"cm.{tag}.{key}.{ch}", d.get(ch, 0), None, 8) for ch in chans}
                tot = c.add(f"cm.{tag}.{key}.total", sum(d.values()), None, 8)
                c.relations.append([tot, list(cells.values())])
                rows.append({"key": key, "total": tot, "cells": cells})
            return rows

        groups = [{"group": g, "channels": {ch: {"rows": c.add(f"cm.g.{g}.{ch}.n", t["rows"], None, 8), "defaults": c.add(f"cm.g.{g}.{ch}.d", t["defaults"], None, 8)}  # noqa: E501
                                            for ch, t in d.items()}} for g, d in mix["groups"].items()]
        channel_mix = {"channels": chans, "by_year": block("by_year", "y"), "by_vintage": block("by_vintage", "v"), "groups": groups}
    dti_missing = [{"name": m["name"], "rows": c.add(f"dtim.{g}.n", m["n_raw"], None, 8), "defaults": c.add(f"dtim.{g}.d", m["bad_raw"], None, 8)}
                   for g, m in enumerate(specs["dti"]["missing"])] if "dti" in specs else []
    merged = [{"variable": v, "name": m["name"], "rows": c.add(f"mm.{v}.{g}.n", m["n_raw"], None, 8), "defaults": c.add(f"mm.{v}.{g}.d", m["bad_raw"], None, 8)}
              for v, sp in specs.items() for g, m in enumerate(sp["missing"]) if m["merged_into"] is not None and m["n_raw"] and v in sc["survivors"]]
    for y, v in res["by_year"]["scorecard"].items():
        c.add(f"y.{y}.rows", v["rows"], None, 8)
        c.add(f"y.{y}.defaults", v["defaults"], None, 8)
    pub = c.publication("results", {"evidence_psi": {k: res["feature_psi"].get(k) for k in ("orig_rate", "orig_spread")}, "discrete": discrete, "dropped_detail": dropped_detail, "channel_mix": channel_mix, "extrapolation": extrap, "extrapolated_psi": {v: res["feature_psi"][v] for v in res.get("feature_range", {})}, "paired": res["paired"], "dti_missing": dti_missing, "merged_missing": merged, "splits": list(res["splits"]), "metrics": res["metrics"], "calibration": res["calibration"], "by_year": res["by_year"], "psi": res["psi"],  # noqa: E501
                                    "scorecard": {k: sc[k] for k in ("target", "pooled_rate", "shift", "points_params", "grade_pd", "scale", "dropped_in_selection",  # noqa: E501
                                                                     "kept_after_corr", "survivors")}
                                    | {"fit": {k: sc["fit"][k] for k in ("coef", "se", "p", "vif", "variables", "n")}},
                                    "xgb": {k: xg[k] for k in ("best", "constraints", "shift", "grade_pd", "features", "shap_mean_abs", "oof_rows", "shap_rows")}})  # noqa: E501
    return _finish(pub, "Phase 2 PD model results", "Phase 2 PD model results: metrics, calibration and stability.", "Phase 2 results", SOURCE)


def build(profile: str, out) -> dict[str, dict]:
    base = out_path(profile).parent
    res = json.loads((base / "results.json").read_text())
    sc = json.loads((base / "scorecard.json").read_text())
    xg = json.loads((base / "xgb.json").read_text())
    specs = json.loads((base / "bins.json").read_text())
    p = config.load_params(profile)["pd"]
    # rows and loans per split-year for the PSI heatmap
    by = {}
    for split in ("dev_train", "oot"):
        w = load_work(profile, split)
        for y in np.unique(w["year"]):
            m = w["year"] == y
            by[f"{split}:{int(y)}"] = {"rows": int(m.sum()), "loans": int(len(np.unique(w["loan"][m])))}
    res["samples_by_year"] = by
    pubs = {"pd_results": results_pub(res, sc, xg, specs, p["discrete_behavioural"]), "pd_roc": roc_pub(res), "pd_points": points_pub(profile, sc, specs),
            "pd_calibration": calibration_pub(res, sc), "pd_shap": shap_pub(profile, xg), "pd_psi": psi_pub(res, p["candidates"])}
    out.mkdir(parents=True, exist_ok=True)
    for name, pub in pubs.items():
        if problems := publish.check(pub):
            raise SystemExit(f"{name} breaks the suppression rule: " + "; ".join(problems[:10]))
        text = json.dumps(pub, separators=(",", ":"), default=float) + "\n"
        if len(text.encode()) >= 1_000_000:
            raise SystemExit(f"{name}.json is over 1 MB")
        (out / f"{name}.json").write_text(text)
    return pubs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real", choices=config.PROFILES)
    a = ap.parse_args()
    out = config.ROOT / "reports" / "json" if a.profile == "real" else config.paths(a.profile)["base"] / "reports" / "json"
    for name, pub in build(a.profile, out).items():
        marks = [c["m"] for c in pub["cells"].values()]
        print(f"{name}: cells={len(marks)} <30={marks.count('<30')} s={marks.count('s')}\n  title: {pub['title']}")


if __name__ == "__main__":
    main()
