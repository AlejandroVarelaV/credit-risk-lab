"""Publish the Phase 3 model results and figures: reports/json/lgd_model.json and lgd_{distribution,ltv,by_year,resolution}.json.

Counts in the figure files are copied, with their marks, from lgd_realised.json, where they were suppressed together with every other
published count. The model file holds coefficients and means only: no count, and no share from which one could be worked out.

  python -m crl.lgd.lgd_publish --profile real
"""
from __future__ import annotations

import argparse
import json

from crl import config, publish
from crl.figure_data import SOURCE
from crl.lgd import model, realised

SPLIT_WORDS = {"dev_holdout": "Development holdout", "oot": "Out of time, 2014-2018"}
REGIMES = {"judicial": "Judicial foreclosure states", "power_of_sale": "Power-of-sale states"}


def pct(v: float, digits: int = 1) -> str:
    return f"{100 * v:.{digits}f}%"


def scrub(obj):
    """Drop every loan count from the results: counts are published only through suppressed cells."""
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items() if k != "loans"}
    return [scrub(v) for v in obj] if isinstance(obj, list) else obj


def bucket_labels(edges: list) -> list[str]:
    return [f"under {edges[0]}", *[f"{a}-{b}" for a, b in zip(edges[:-1], edges[1:], strict=True)], f"{edges[-1]} and over", "no value"]


def subset(master: dict, ids: list[str], relations: list) -> dict:
    """A publication holding some of the master's cells with the marks they already have."""
    return {"min_cell": master["min_cell"], "cells": {c: master["cells"][c] for c in ids}, "relations": relations, "tables": [],
            "loans": {c: n for c, n in master["loans"].items() if c in ids}, "per": {c: k for c, k in master["per"].items() if c in ids}}


def total(master: dict, ids: list[str]) -> int | None:
    values = [master["cells"][c]["v"] for c in ids]
    return None if any(v is None for v in values) else sum(values)


def finish(pub: dict, kind: str, figure: dict, title: str, subtitle: str, note: str, alt: str) -> dict:
    pub.update(kind=kind, figure=figure, title=title, subtitle=subtitle, note=note, alt=alt)
    return pub


def results_pub(mdl: dict, res: dict, master: dict, params: dict) -> dict:
    res = scrub(res)
    # q (share with a loss) comes from the suppressed cells; without it, S and the two terms would give it away
    cells = master["cells"]
    ids = [f"dt.{g}.{k}" for g in ("down", "other") for k in ("zero", "loss", "all")]
    if any(cells[c]["v"] is None for c in ids):
        res["downturn"]["decomposition"]["dw"] = None
    stages = {}
    for stage in ("loss", "severity"):
        fit, specs = mdl[stage]["fit"], mdl[stage]["specs"]
        stages[stage] = {"const": {k: fit[k]["const"] for k in ("coef", "se", "p")},
                         "variables": [{"variable": v, "coef": fit["coef"][v], "se": fit["se"][v], "p": fit["p"][v], "vif": fit["vif"][v],
                                        "strength": specs[v]["iv"], "bins": len(specs[v]["bins"])} for v in fit["variables"]],
                         "dropped": mdl[stage]["dropped"],
                         "unseen_levels": {v: s["unseen_in_training"] for v, s in specs.items() if s.get("unseen_in_training")}}
    labels = bucket_labels(params["lgd"]["ltv_bucket_edges"])
    bench = [{"bucket": labels[i], "mean": b["mean"], "overall": b.get("overall", False)} for i, b in enumerate(mdl["benchmark"])]
    pub = publish.make({}, [], [])
    return {**pub, "kind": "results", "figure": {"stages": stages, "benchmark": bench, "bucket_labels": labels, **res}}


def distribution_pub(master: dict) -> dict:
    hist = [f"hist.{i}" for i in range(len(realised.HIST_EDGES) + 1)]
    pub = subset(master, [*hist, "sample.all"], [["sample.all", hist]])
    # over half = everything minus the bins up to half: the top bins may be hidden one by one
    n, zero, low = master["cells"]["sample.all"]["v"], master["cells"]["hist.0"]["v"], total(master, hist[:6])
    half = None if n is None or low is None else n - low
    title = "How the loss on a default is spread"
    if zero is not None and n:
        title = f"{pct(zero / n, 0)} of defaults cost nothing"
        title += f"; {pct(half / n, 0)} lose more than half of the balance" if half is not None else ""
    return finish(pub, "lgd_distribution", {"bins": hist, "total": "sample.all"}, title,
                  "Share of default episodes by loss given default, before the cap at 100%",
                  f"Estimation sample: liquidated, cured and prepaid episodes. Losses below zero count as no loss. {SOURCE}",
                  f"Bar chart of loss given default. {title}.")


def ltv_pub(res: dict, params: dict) -> dict:
    labels = bucket_labels(params["lgd"]["ltv_bucket_edges"])
    panels = []
    for split, words in SPLIT_WORDS.items():
        rows = []
        for i in range(len(labels)):
            both = res["by_bucket"][split][str(i)]
            two, bench = both["two_stage"]["dw"], both["benchmark"]["dw"]
            rows.append(None if two["realised"]["v"] is None else
                        {"realised": two["realised"]["v"], "realised_ci": two["realised"]["ci"], "model": two["predicted"]["v"],
                         "model_ci": two["predicted"]["ci"], "benchmark": bench["predicted"]["v"]})
        panels.append({"label": words, "rows": rows})
    oot = res["metrics"]["oot"]["two_stage"]["combined"]["dw"]
    word = "above" if oot["bias"]["v"] > 0 else "below"
    title = (f"Out of time the model predicts {pct(oot['predicted']['v'])} on average, {pct(abs(oot['bias']['v']))[:-1]} points {word} "
             f"the realised {pct(oot['realised']['v'])}")
    pub = publish.make({}, [], [])
    return finish(pub, "lgd_ltv", {"labels": labels, "panels": panels}, title,
                  "Mean loss given default by updated loan-to-value at default: realised, model and LTV benchmark",
                  f"Lines on the model points and realised bars: 95% intervals from resamples of loans. Buckets under 30 loans are not drawn. {SOURCE}",  # noqa: E501
                  f"Predicted against realised loss by updated LTV bucket, development holdout and out of time. {title}.")


def by_year_pub(res: dict, master: dict, params: dict) -> dict:
    years = sorted(res["by_year"])
    ids, relations = [], []
    for y in years:
        ids += [f"y.{y}.cured", f"y.{y}.all"]
    pub = subset(master, ids, relations)
    rows = [{"year": int(y), "realised": res["by_year"][y]["two_stage"]["dw"]["realised"]["v"],
             "model": res["by_year"][y]["two_stage"]["dw"]["predicted"]["v"],
             "cured": f"y.{y}.cured", "all": f"y.{y}.all"} for y in years]
    d = res["downturn"]["decomposition"]
    title = "Loss per default by the year of default"
    if d["dw"]:
        w = d["dw"]
        title = (f"Downturn defaults lost {pct(w['lgd_down'])} against {pct(w['lgd_other'])}: deeper losses explain "
                 f"{100 * w['from_severity']:.1f} points, fewer no-loss endings {100 * w['from_cure']:.1f}")
    down = params["lgd"]["downturn_years"]
    return finish(pub, "lgd_by_year", {"rows": rows, "downturn_years": down}, title,
                  "Mean loss given default and cure share of all default episodes",
                  f"Shaded: {down[0]}-{down[-1]}. 2013 is in no sample. Cure share counts every episode of the year, unfinished ones too. {SOURCE}",
                  f"Loss and cure share by default year. {title}.")


def resolution_pub(master: dict, params: dict) -> dict:
    edges = params["lgd"]["resolution_month_edges"]
    n = len(edges) + 1
    ids, relations, series = [], [], []
    for g, words in REGIMES.items():
        bins = [f"res.{g}.{i}" for i in range(n)]
        ids += [*bins, f"res.{g}.all"]
        relations.append([f"res.{g}.all", bins])
        series.append({"label": words, "bins": bins, "total": f"res.{g}.all"})
    pub = subset(master, ids, relations)
    cut = edges.index(24) + 1
    long = {}
    for g in REGIMES:
        whole, late = master["cells"][f"res.{g}.all"]["v"], total(master, [f"res.{g}.{i}" for i in range(cut, n)])
        long[g] = None if late is None or not whole else late / whole
    title = "Months from default to liquidation, by foreclosure process"
    if None not in long.values():
        title = (f"{pct(long['judicial'], 0)} of liquidations in judicial states took 24 months or more, "
                 f"against {pct(long['power_of_sale'], 0)} in power-of-sale states")
    labels = [f"under {edges[0]}", *[f"{a}-{b - 1}" for a, b in zip(edges[:-1], edges[1:], strict=True)], f"{edges[-1]}+"]
    return finish(pub, "lgd_resolution", {"labels": labels, "series": series}, title, "Share of liquidated episodes by months to resolution",
                  f"Judicial list: Gerardi, Lambie-Hanson and Willen (2011), Table 2. Territories are not drawn. {SOURCE}",
                  f"Months to resolution, judicial against power-of-sale states. {title}.")


def build(profile: str) -> dict[str, dict]:
    params = config.load_params(profile)
    out = realised.out_dir(profile)
    master = json.loads((out / "lgd_realised.json").read_text())
    model_path = model.paths(profile)[0]
    mdl = json.loads(model_path.read_text())
    res = json.loads(model_path.with_name("results.json").read_text())
    pubs = {"lgd_model": results_pub(mdl, res, master, params), "lgd_distribution": distribution_pub(master),
            "lgd_ltv": ltv_pub(res, params), "lgd_by_year": by_year_pub(res, master, params),
            "lgd_resolution": resolution_pub(master, params)}
    for name, pub in pubs.items():
        if problems := publish.check(pub):
            raise SystemExit(f"{name} breaks the suppression rule: " + "; ".join(problems[:10]))
        text = json.dumps(pub, separators=(",", ":"), default=float, allow_nan=False) + "\n"
        if len(text.encode()) >= 1_000_000:
            raise SystemExit(f"{name}.json is over 1 MB")
        (out / f"{name}.json").write_text(text)
    return pubs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    for name, pub in build(ap.parse_args().profile).items():
        print(name, pub.get("title", ""))
